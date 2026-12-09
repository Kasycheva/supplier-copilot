"""Розпізнавання договору поставки з PDF (pdfplumber): реквізити, пункти, специфікація цін.

Договір розбирається ЗА ПУНКТАМИ («3.1. Покупець оплачує…»), а не як суцільний текст:
так можна порівнювати редакції пункт із пунктом і посилатися на конкретний пункт у відповіді.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from decimal import Decimal

import pdfplumber
from pydantic import BaseModel

from supplier_copilot.invoices.extract_pdf import MONTHS, NotRecognized, parse_amount


class Clause(BaseModel):
    clause_no: str  # «3.1»
    section: str  # «Порядок розрахунків»
    body: str


class SpecLine(BaseModel):
    name: str
    unit: str
    price: Decimal


class ContractDoc(BaseModel):
    number: str
    supplier_name: str
    signed_on: date
    redaction_date: date | None  # дата редакції; None — перша редакція
    effective_from: date
    prices_include_vat: bool  # як вказано ціни в специфікації
    clauses: list[Clause]
    spec: list[SpecLine]


SECTION = re.compile(r"^(\d+)\. ([А-ЯҐЄІЇ'’\- ]+)$")
CLAUSE = re.compile(r"^(\d+\.\d+)\. (.+)$")
STOP = ("РЕКВІЗИТИ ТА ПІДПИСИ СТОРІН",)


def _date(text: str) -> date:
    return datetime.strptime(text, "%d.%m.%Y").date()


def extract_contract(content: bytes) -> ContractDoc:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        pages = [p.extract_text() or "" for p in doc.pages]
        tables = [t for p in doc.pages for t in p.extract_tables()]
    lines = [ln for page in pages for ln in page.splitlines() if not re.fullmatch(r"стор\. \d+", ln.strip())]
    text = "\n".join(lines)

    number = re.search(r"ДОГОВІР ПОСТАВКИ № (\S+)", text)
    signed = re.search(r"м\. .+?\s(\d{1,2}) (\w+) (\d{4}) р\.", text)
    supplier = re.search(r"^(.+?) \(далі — Постачальник\)", text, flags=re.MULTILINE)
    if not (number and signed and supplier) or signed.group(2) not in MONTHS:
        raise NotRecognized("це не договір поставки знайомого вигляду")
    signed_on = date(int(signed.group(3)), MONTHS[signed.group(2)], int(signed.group(1)))
    redaction = re.search(r"Редакція від (\d{2}\.\d{2}\.\d{4}), чинна з (\d{2}\.\d{2}\.\d{4})", text)

    clauses: list[Clause] = []
    section = ""
    for ln in lines:
        if ln.strip() in STOP:
            break
        if m := SECTION.match(ln.strip()):
            section = m.group(2).strip().capitalize()
        elif m := CLAUSE.match(ln.strip()):
            clauses.append(Clause(clause_no=m.group(1), section=section, body=m.group(2).strip()))
        elif clauses and section and ln.strip():
            clauses[-1].body += " " + ln.strip()  # продовження пункту на наступному рядку
    if not clauses:
        raise NotRecognized("не знайдено пунктів договору")

    spec_table = next((t for t in tables if t and t[0] and (t[0][0] or "").strip() == "№"), None)
    if not spec_table:
        raise NotRecognized("не знайдено специфікації")
    price_header = (spec_table[0][-1] or "").replace("\n", " ")
    spec = [
        SpecLine(
            name=(row[1] or "").replace("\n", " ").strip(), unit=(row[2] or "").strip(), price=parse_amount(row[3])
        )
        for row in spec_table[1:]
        if row and (row[0] or "").strip().isdigit()
    ]
    return ContractDoc(
        number=number.group(1),
        supplier_name=supplier.group(1).strip(),
        signed_on=signed_on,
        redaction_date=_date(redaction.group(1)) if redaction else None,
        effective_from=_date(redaction.group(2)) if redaction else signed_on,
        prices_include_vat="без ПДВ" not in price_header and "з ПДВ" in price_header,  # «без ПДВ» містить «з ПДВ»!
        clauses=clauses,
        spec=spec,
    )
