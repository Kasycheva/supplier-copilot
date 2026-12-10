"""Читання й запис у базу для завантаження накладних. Працює під роллю застосунку (sc_app)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal

import psycopg

from supplier_copilot.invoices.normalize import Catalog, Synonym
from supplier_copilot.invoices.schemas import ExtractedInvoice, LineMatch


def load_catalog(conn: psycopg.Connection) -> Catalog:
    suppliers = {
        code: {"id": sid, "name": name, "vat_payer": vat}
        for sid, code, name, vat in conn.execute("SELECT id, code, name, vat_payer FROM core.suppliers")
    }
    locations = {
        code: {"id": lid, "name": name} for lid, code, name in conn.execute("SELECT id, code, name FROM core.locations")
    }
    products = {
        code: {"id": pid, "name": name, "unit": unit, "vat_rate": rate}
        for pid, code, name, unit, rate in conn.execute("SELECT id, code, name, unit, vat_rate FROM core.products")
    }
    synonyms = [
        Synonym(key=key, product_code=pcode, supplier_code=scode)
        for key, pcode, scode in conn.execute(
            "SELECT s.synonym_key, p.code, sup.code FROM core.product_synonyms s"
            " JOIN core.products p ON p.id = s.product_id LEFT JOIN core.suppliers sup ON sup.id = s.supplier_id"
        )
    ]
    return Catalog(suppliers=suppliers, locations=locations, products=products, synonyms=synonyms)


def store_document(
    conn: psycopg.Connection, content: bytes, file_name: str, mime_type: str, kind: str
) -> tuple[int, bool]:
    """Зберігає файл. Повертає (id, чи_вже_був). Той самий файл (за sha256) вдруге не зберігається."""
    digest = hashlib.sha256(content).hexdigest()
    row = conn.execute("SELECT id FROM core.documents WHERE sha256 = %s", (digest,)).fetchone()
    if row:
        return row[0], True
    doc_id = conn.execute(
        "INSERT INTO core.documents (kind, file_name, sha256, content, mime_type)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (kind, file_name, digest, content, mime_type),
    ).fetchone()[0]
    return doc_id, False


def load_document(conn: psycopg.Connection, document_id: int) -> tuple[bytes, str, str]:
    content, mime, name = conn.execute(
        "SELECT content, mime_type, file_name FROM core.documents WHERE id = %s", (document_id,)
    ).fetchone()
    return bytes(content), mime, name


def find_same_number(conn: psycopg.Connection, supplier_id: int, number: str) -> list[dict]:
    """Уже підтверджені накладні цього постачальника з тим самим номером (можливий дубль)."""
    rows = conn.execute(
        "SELECT id, invoice_date, total FROM core.invoices"
        " WHERE supplier_id = %s AND number = %s AND status = 'confirmed'",
        (supplier_id, number),
    ).fetchall()
    return [{"id": r[0], "invoice_date": r[1], "total": r[2]} for r in rows]


def contract_for(conn: psycopg.Connection, supplier_id: int, on: datetime | object) -> int | None:
    """Редакція договору, чинна на дату накладної (договори завантажуються на етапі 4)."""
    row = conn.execute(
        "SELECT id FROM core.contracts WHERE supplier_id = %s AND effective_from <= %s"
        " AND (effective_to IS NULL OR effective_to >= %s) ORDER BY effective_from DESC LIMIT 1",
        (supplier_id, on, on),
    ).fetchone()
    return row[0] if row else None


def save_invoice(
    conn: psycopg.Connection,
    invoice: ExtractedInvoice,
    matches: list[LineMatch],
    catalog: Catalog,
    supplier_code: str,
    location_code: str,
    document_id: int | None,
    status: str,
    standard_rate: Decimal,
) -> int:
    """Записує накладну й рядки однією транзакцією.

    Ставка ПДВ рядка: як надрукована; якщо колонки ставки немає — ставка товару, інакше основна ставка компанії.
    """
    supplier_id = catalog.suppliers[supplier_code]["id"]
    by_line = {m.line_no: m for m in matches}

    def product_code(line_no: int) -> str | None:
        m = by_line.get(line_no)
        return m.product_code if m else None

    def rate(ln) -> Decimal:
        if ln.vat_rate is not None:
            return ln.vat_rate
        code = product_code(ln.line_no)
        product_rate = catalog.products[code]["vat_rate"] if code else None
        return product_rate if product_rate is not None else standard_rate

    with conn.transaction():
        invoice_id = conn.execute(
            "INSERT INTO core.invoices (number, invoice_date, supplier_id, location_id, contract_id, document_id,"
            " subtotal, vat, total, vat_shown, status, confirmed_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                invoice.number,
                invoice.invoice_date,
                supplier_id,
                catalog.locations[location_code]["id"],
                contract_for(conn, supplier_id, invoice.invoice_date),
                document_id,
                invoice.subtotal,
                invoice.vat,
                invoice.total,
                invoice.vat_shown,
                status,
                datetime.now(UTC) if status == "confirmed" else None,
            ),
        ).fetchone()[0]
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO core.invoice_lines (invoice_id, line_no, kind, written_name, product_id, unit,"
                " qty, price, amount, match_method, vat_rate) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        invoice_id,
                        ln.line_no,
                        ln.kind,
                        ln.written_name,
                        catalog.products[product_code(ln.line_no)]["id"] if product_code(ln.line_no) else None,
                        ln.unit,
                        ln.qty,
                        ln.price,
                        ln.amount,
                        by_line[ln.line_no].method if by_line.get(ln.line_no) else None,
                        rate(ln),
                    )
                    for ln in invoice.lines
                ],
            )
    return invoice_id
