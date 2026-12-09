"""Договоры в базе: сохранение редакции с отпечатками пунктов, чтение для сравнения, письма о ценах."""

from __future__ import annotations

import io
import re
from datetime import datetime, timedelta

import pdfplumber
import psycopg

from supplier_copilot.config import Settings
from supplier_copilot.contracts.extract import Clause, ContractDoc
from supplier_copilot.contracts.terms import extract_terms
from supplier_copilot.invoices.extract_pdf import NotRecognized, parse_amount
from supplier_copilot.invoices.normalize import Catalog, match_line
from supplier_copilot.invoices.schemas import ExtractedLine
from supplier_copilot.llm import document_text, embed


def vector_literal(values: list[float]) -> str:
    """Список чисел → текст '[0.1,0.2,…]', который Postgres приводит к типу vector."""
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


def clause_text(clause: Clause) -> str:
    return document_text(clause.body, f"{clause.section}, пункт {clause.clause_no}")


def save_contract(
    conn: psycopg.Connection, doc: ContractDoc, catalog: Catalog, document_id: int | None, settings: Settings
) -> tuple[int, int]:
    """Сохраняет редакцию договора. Возвращает (id, номер редакции). Повторно ту же редакцию не сохраняет."""
    supplier = catalog.supplier_by_name(doc.supplier_name)
    if supplier is None:
        raise NotRecognized(f"поставщика «{doc.supplier_name}» нет в справочнике")
    supplier_id = catalog.suppliers[supplier]["id"]
    same = conn.execute(
        "SELECT id, version FROM core.contracts WHERE supplier_id = %s AND number = %s AND effective_from = %s",
        (supplier_id, doc.number, doc.effective_from),
    ).fetchone()
    if same:
        return same[0], same[1]

    vectors = embed([clause_text(c) for c in doc.clauses], settings)  # до транзакции: запрос к модели долгий
    with conn.transaction():
        version = conn.execute(
            "SELECT coalesce(max(version), 0) + 1 FROM core.contracts WHERE supplier_id = %s AND number = %s",
            (supplier_id, doc.number),
        ).fetchone()[0]
        # Предыдущая редакция действует до дня перед вступлением новой
        conn.execute(
            "UPDATE core.contracts SET effective_to = %s"
            " WHERE supplier_id = %s AND number = %s AND effective_to IS NULL AND effective_from < %s",
            (doc.effective_from - timedelta(days=1), supplier_id, doc.number, doc.effective_from),
        )
        contract_id = conn.execute(
            "INSERT INTO core.contracts (supplier_id, number, version, signed_on, redaction_date, effective_from,"
            " prices_include_vat, document_id, terms) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                supplier_id,
                doc.number,
                version,
                doc.signed_on,
                doc.redaction_date,
                doc.effective_from,
                doc.prices_include_vat,
                document_id,
                extract_terms([c.model_dump() for c in doc.clauses]).model_dump_json(),
            ),
        ).fetchone()[0]
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO core.contract_clauses (contract_id, clause_no, section, body, embedding, embedding_model)"
                " VALUES (%s, %s, %s, %s, %s::vector, %s)",
                [
                    (contract_id, c.clause_no, c.section, c.body, vector_literal(v), settings.embedding_model)
                    for c, v in zip(doc.clauses, vectors, strict=True)
                ],
            )
        for n, row in enumerate(doc.spec, start=1):
            probe = ExtractedLine(
                line_no=n, kind="goods", written_name=row.name, unit=row.unit, qty=1, price=row.price, amount=row.price
            )
            product = match_line(probe, supplier, catalog).product_code
            if product is None:
                raise NotRecognized(f"товар специфікації «{row.name}» не знайдено в довіднику")
            conn.execute(
                "INSERT INTO core.contract_prices (contract_id, product_id, supplier_name, price)"
                " VALUES (%s, %s, %s, %s)",
                (contract_id, catalog.products[product]["id"], row.name, row.price),
            )
    return contract_id, version


def load_clauses(conn: psycopg.Connection, contract_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT clause_no, section, body, embedding::text FROM core.contract_clauses WHERE contract_id = %s"
        " ORDER BY string_to_array(clause_no, '.')::int[]",
        (contract_id,),
    ).fetchall()
    return [
        {"clause_no": r[0], "section": r[1], "body": r[2], "embedding": [float(x) for x in r[3].strip("[]").split(",")]}
        for r in rows
    ]


def load_contract(conn: psycopg.Connection, contract_id: int) -> dict:
    row = conn.execute(
        "SELECT c.id, s.code, s.name, s.vat_payer, c.number, c.version, c.effective_from, c.prices_include_vat"
        " FROM core.contracts c JOIN core.suppliers s ON s.id = c.supplier_id WHERE c.id = %s",
        (contract_id,),
    ).fetchone()
    prices = conn.execute(
        "SELECT p.code, p.name, cp.supplier_name, cp.price FROM core.contract_prices cp"
        " JOIN core.products p ON p.id = cp.product_id WHERE cp.contract_id = %s ORDER BY cp.id",
        (contract_id,),
    ).fetchall()
    return {
        "id": row[0],
        "supplier_code": row[1],
        "supplier_name": row[2],
        "vat_payer": row[3],
        "number": row[4],
        "version": row[5],
        "effective_from": row[6].isoformat(),
        "prices_include_vat": row[7],
        "clauses": load_clauses(conn, contract_id),
        "prices": [
            {"product_code": p[0], "product_name": p[1], "supplier_name": p[2], "price": str(p[3])} for p in prices
        ],
    }


# ---------- повідомлення про зміну цін ----------


def extract_price_notice(content: bytes) -> dict:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        text = " ".join((p.extract_text() or "").replace("\n", " ") for p in doc.pages)
    m = re.search(
        r"від (\d{2}\.\d{2}\.\d{4}).*?Договору поставки № (\S+).*?з (\d{2}\.\d{2}\.\d{4}) ціна на товар «(.+?)» "
        r"становитиме ([\d\s]+,\d{2})",
        text,
    )
    supplier = re.search(r"Директор (.+?)\s+_", text)
    if not m or not supplier:
        raise NotRecognized("это не письмо об изменении цены знакомого вида")
    return {
        "notice_date": datetime.strptime(m.group(1), "%d.%m.%Y").date(),
        "contract_number": m.group(2),
        "effective_from": datetime.strptime(m.group(3), "%d.%m.%Y").date(),
        "product_name": m.group(4),
        "new_price": parse_amount(m.group(5)),
        "supplier_name": supplier.group(1).strip(),
    }


def save_price_notice(conn: psycopg.Connection, notice: dict, catalog: Catalog, document_id: int) -> bool:
    supplier = catalog.supplier_by_name(notice["supplier_name"])
    product = match_line(
        ExtractedLine(line_no=1, kind="goods", written_name=notice["product_name"], unit="", qty=1, price=0, amount=0),
        supplier,
        catalog,
    ).product_code
    if supplier is None or product is None:
        raise NotRecognized("не удалось определить поставщика или товар письма")
    if conn.execute("SELECT 1 FROM core.price_notices WHERE document_id = %s", (document_id,)).fetchone():
        return False
    conn.execute(
        "INSERT INTO core.price_notices (supplier_id, product_id, notice_date, effective_from, new_price, document_id)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (
            catalog.suppliers[supplier]["id"],
            catalog.products[product]["id"],
            notice["notice_date"],
            notice["effective_from"],
            notice["new_price"],
            document_id,
        ),
    )
    return True
