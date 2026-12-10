"""Розпізнавання договору поставки з PDF (pdfplumber): реквізити, пункти, специфікація цін.

Договір розбирається ЗА ПУНКТАМИ («3.1. Покупець оплачує…»), а не як суцільний текст:
так можна порівнювати редакції пункт із пунктом і посилатися на конкретний пункт у відповіді.
"""

from __future__ import annotations

import io
import re
from datetime import date
from decimal import Decimal

import pdfplumber
from pydantic import BaseModel

from supplier_copilot.lang import Lang, NotRecognized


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


CLAUSE = re.compile(r"^(\d+\.\d+)\. (.+)$")
SECTION = re.compile(r"^(\d+)\. (\D+)$")


def _is_section(line: str) -> re.Match | None:
    """Заголовок розділу: «3. ПОРЯДОК РОЗРАХУНКІВ» — номер і текст великими літерами (будь-якою мовою)."""
    m = SECTION.match(line)
    return m if m and m.group(2).upper() == m.group(2) and any(ch.isalpha() for ch in m.group(2)) else None


def extract_contract(content: bytes, L: Lang) -> ContractDoc:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        pages = [p.extract_text() or "" for p in doc.pages]
        tables = [t for p in doc.pages for t in p.extract_tables()]
    footer = L.rx("parse.page_footer")
    lines = [ln for page in pages for ln in page.splitlines() if not footer.fullmatch(ln.strip())]
    text = "\n".join(lines)

    P = "parse.contract"
    number = L.rx(f"{P}.number").search(text)
    signed = L.rx(f"{P}.signed").search(text)
    supplier = L.rx(f"{P}.supplier", re.MULTILINE).search(text)
    signed_on = L.date_from_match(signed) if signed else None
    if not (number and signed_on and supplier):
        raise NotRecognized("це не договір поставки знайомого вигляду")
    redaction = L.rx(f"{P}.redaction").search(text)
    stop = L.t("contract.requisites")

    clauses: list[Clause] = []
    section = ""
    for ln in lines:
        if ln.strip() == stop:
            break
        if m := _is_section(ln.strip()):
            section = m.group(2).strip().capitalize()
        elif m := CLAUSE.match(ln.strip()):
            clauses.append(Clause(clause_no=m.group(1), section=section, body=m.group(2).strip()))
        elif clauses and section and ln.strip():
            clauses[-1].body += " " + ln.strip()  # продовження пункту на наступному рядку
    if not clauses:
        raise NotRecognized("не знайдено пунктів договору")

    header = L.raw("contract.spec_columns")[0]
    spec_table = next((t for t in tables if t and t[0] and (t[0][0] or "").strip() == header), None)
    if not spec_table:
        raise NotRecognized("не знайдено специфікації")
    price_header = (spec_table[0][-1] or "").replace("\n", " ")
    spec = [
        SpecLine(
            name=(row[1] or "").replace("\n", " ").strip(), unit=(row[2] or "").strip(), price=L.parse_amount(row[-1])
        )
        for row in spec_table[1:]
        if row and (row[0] or "").strip().isdigit()
    ]
    # «без ПДВ» містить «з ПДВ», тому спершу перевіряємо «без»
    with_vat, without_vat = L.t(f"{P}.price_with_vat"), L.t(f"{P}.price_without_vat")
    return ContractDoc(
        number=number.group("number"),
        supplier_name=supplier.group("name").strip(),
        signed_on=signed_on,
        redaction_date=L.parse_short_date(redaction.group("date")) if redaction else None,
        effective_from=L.parse_short_date(redaction.group("effective")) if redaction else signed_on,
        prices_include_vat=without_vat not in price_header and with_vat in price_header,
        clauses=clauses,
        spec=spec,
    )
