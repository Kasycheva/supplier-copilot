"""Договори в базі: збереження редакції з відбитками пунктів, читання для порівняння, листи про ціни."""

from __future__ import annotations

import io
from datetime import timedelta

import pdfplumber
import psycopg

from supplier_copilot.config import Settings
from supplier_copilot.contracts.extract import Clause, ContractDoc
from supplier_copilot.contracts.terms import extract_terms
from supplier_copilot.invoices.normalize import Catalog, match_line
from supplier_copilot.invoices.schemas import ExtractedLine
from supplier_copilot.lang import Lang, NotRecognized
from supplier_copilot.llm import document_text, embed


def vector_literal(values: list[float]) -> str:
    """Список чисел → текст '[0.1,0.2,…]', який Postgres приводить до типу vector."""
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


def clause_text(clause: Clause, L: Lang) -> str:
    return document_text(clause.body, L.t("refs.clause_context", section=clause.section, clause=clause.clause_no))


def save_contract(
    conn: psycopg.Connection,
    doc: ContractDoc,
    catalog: Catalog,
    document_id: int | None,
    settings: Settings,
    L: Lang,
) -> tuple[int, int]:
    """Зберігає редакцію договору. Повертає (id, номер редакції). Повторно ту саму редакцію не зберігає."""
    supplier = catalog.supplier_by_name(doc.supplier_name)
    if supplier is None:
        raise NotRecognized(f"постачальника «{doc.supplier_name}» немає в довіднику")
    supplier_id = catalog.suppliers[supplier]["id"]
    same = conn.execute(
        "SELECT id, version FROM core.contracts WHERE supplier_id = %s AND number = %s AND effective_from = %s",
        (supplier_id, doc.number, doc.effective_from),
    ).fetchone()
    if same:
        return same[0], same[1]

    vectors = embed([clause_text(c, L) for c in doc.clauses], settings)  # до транзакції: запит до моделі довгий
    with conn.transaction():
        version = conn.execute(
            "SELECT coalesce(max(version), 0) + 1 FROM core.contracts WHERE supplier_id = %s AND number = %s",
            (supplier_id, doc.number),
        ).fetchone()[0]
        # Попередня редакція діє до дня перед набранням чинності новою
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
                extract_terms([c.model_dump() for c in doc.clauses], L).model_dump_json(),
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
        "SELECT p.code, p.name, cp.supplier_name, cp.price, p.vat_rate FROM core.contract_prices cp"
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
            {
                "product_code": p[0],
                "product_name": p[1],
                "supplier_name": p[2],
                "price": str(p[3]),
                "vat_rate": None if p[4] is None else str(p[4]),
            }
            for p in prices
        ],
    }


# ---------- повідомлення про зміну цін ----------


def extract_price_notice(content: bytes, L: Lang) -> dict:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        text = " ".join((p.extract_text() or "").replace("\n", " ") for p in doc.pages)
    m = L.rx("parse.notice.body").search(text)
    supplier = L.rx("parse.notice.supplier").search(text)
    if not m or not supplier:
        raise NotRecognized("це не лист про зміну ціни знайомого вигляду")
    return {
        "notice_date": L.parse_short_date(m.group("date")),
        "contract_number": m.group("number"),
        "effective_from": L.parse_short_date(m.group("effective")),
        "product_name": m.group("product"),
        "new_price": L.parse_amount(m.group("price")),
        "supplier_name": supplier.group("name").strip(),
    }


def save_price_notice(conn: psycopg.Connection, notice: dict, catalog: Catalog, document_id: int) -> bool:
    supplier = catalog.supplier_by_name(notice["supplier_name"])
    product = match_line(
        ExtractedLine(line_no=1, kind="goods", written_name=notice["product_name"], unit="", qty=1, price=0, amount=0),
        supplier,
        catalog,
    ).product_code
    if supplier is None or product is None:
        raise NotRecognized("не вдалося визначити постачальника або товар листа")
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
