"""Перегляд накладних для інтерфейсу: список із фільтрами та картка накладної з рядками й розбіжностями."""

from __future__ import annotations

import psycopg


def _rows(cur) -> list[dict]:
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def list_invoices(
    conn: psycopg.Connection,
    *,
    supplier: str | None = None,
    location: str | None = None,
    month: str | None = None,  # «2026-03»
    only_issues: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    where = ["i.status = 'confirmed'"]
    params: dict = {"limit": limit, "offset": offset}
    if supplier:
        where.append("s.code = %(supplier)s")
        params["supplier"] = supplier
    if location:
        where.append("l.code = %(location)s")
        params["location"] = location
    if month:
        where.append("to_char(i.invoice_date, 'YYYY-MM') = %(month)s")
        params["month"] = month
    if only_issues:
        where.append("EXISTS (SELECT 1 FROM core.findings f WHERE f.invoice_id = i.id)")
    condition = " AND ".join(where)
    total = conn.execute(
        f"SELECT count(*) FROM core.invoices i JOIN core.suppliers s ON s.id = i.supplier_id"  # noqa: S608
        f" JOIN core.locations l ON l.id = i.location_id WHERE {condition}",
        params,
    ).fetchone()[0]
    items = _rows(
        conn.execute(
            f"""
        SELECT i.id, i.number, i.invoice_date, s.code AS supplier_code, s.name AS supplier_name,
               l.code AS location_code, l.name AS location_name, i.total, i.vat_shown, i.document_id,
               (SELECT count(*) FROM core.findings f WHERE f.invoice_id = i.id) AS findings,
               (SELECT coalesce(sum(overpayment), 0) FROM core.findings f WHERE f.invoice_id = i.id) AS overpayment
        FROM core.invoices i
        JOIN core.suppliers s ON s.id = i.supplier_id
        JOIN core.locations l ON l.id = i.location_id
        WHERE {condition}
        ORDER BY i.invoice_date DESC, i.number
        LIMIT %(limit)s OFFSET %(offset)s
        """,  # noqa: S608 — condition зібрано з фіксованих фрагментів, значення — параметри
            params,
        )
    )
    return {"total": total, "items": items}


def invoice_detail(conn: psycopg.Connection, invoice_id: int) -> dict | None:
    head = _rows(
        conn.execute(
            """
        SELECT i.id, i.number, i.invoice_date, s.code AS supplier_code, s.name AS supplier_name, s.vat_payer,
               l.code AS location_code, l.name AS location_name, i.subtotal, i.vat, i.total, i.vat_shown,
               i.document_id, c.number AS contract_number, c.version AS contract_version,
               c.document_id AS contract_document_id
        FROM core.invoices i
        JOIN core.suppliers s ON s.id = i.supplier_id
        JOIN core.locations l ON l.id = i.location_id
        LEFT JOIN core.contracts c ON c.id = i.contract_id
        WHERE i.id = %s
        """,
            (invoice_id,),
        )
    )
    if not head:
        return None
    lines = _rows(
        conn.execute(
            """
        SELECT l.line_no, l.kind, l.written_name, p.code AS product_code, p.name AS product_name,
               cat.name AS category_name, l.unit, l.qty, l.price, l.amount, l.vat_rate, l.match_method
        FROM core.invoice_lines l
        LEFT JOIN core.products p ON p.id = l.product_id
        LEFT JOIN core.product_groups g ON g.id = p.group_id
        LEFT JOIN core.categories cat ON cat.id = g.category_id
        WHERE l.invoice_id = %s ORDER BY l.line_no
        """,
            (invoice_id,),
        )
    )
    findings = _rows(
        conn.execute(
            """
        SELECT f.kind, f.line_no, f.clause_no, f.expected, f.actual, f.overpayment,
               a.number AS act_number, a.document_id AS act_document_id
        FROM core.findings f LEFT JOIN core.acts a ON a.id = f.act_id
        WHERE f.invoice_id = %s ORDER BY f.overpayment DESC
        """,
            (invoice_id,),
        )
    )
    return {**head[0], "lines": lines, "findings": findings}


def catalog(conn: psycopg.Connection) -> dict:
    """Довідники для фільтрів інтерфейсу."""
    return {
        "suppliers": _rows(conn.execute("SELECT code, name, vat_payer FROM core.suppliers ORDER BY name")),
        "locations": _rows(conn.execute("SELECT code, name FROM core.locations ORDER BY name")),
        "products": _rows(
            conn.execute(
                "SELECT p.code, p.name, p.unit, g.name AS group_name, c.code AS category_code, c.name AS category_name"
                " FROM core.products p JOIN core.product_groups g ON g.id = p.group_id"
                " JOIN core.categories c ON c.id = g.category_id"
                " WHERE EXISTS (SELECT 1 FROM core.invoice_lines l WHERE l.product_id = p.id) ORDER BY p.name"
            )
        ),
        "months": [
            r[0] for r in conn.execute("SELECT DISTINCT to_char(invoice_date, 'YYYY-MM') FROM core.invoices ORDER BY 1")
        ],
    }
