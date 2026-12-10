"""Аналітика закупівель: звичайний SQL за вітринами agent.*. Модель не бере участі.

Усі суми у валюті компанії. У рядках накладних price і amount — без ПДВ; у шапці total — з ПДВ.
"""

from __future__ import annotations

from decimal import Decimal

import psycopg


def _rows(cur) -> list[dict]:
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def overview(conn: psycopg.Connection, location: str | None = None) -> dict:
    """Перший екран: скільки під питанням, що подорожчало, що змінилося в договорах.

    location — код об'єкта; None — усі об'єкти разом. Зміни в договорах від об'єкта не залежать.
    """
    where = {"loc": location}
    totals = conn.execute(
        "SELECT count(*), coalesce(sum(total), 0), min(invoice_date), max(invoice_date) FROM agent.invoices"
        " WHERE %(loc)s::text IS NULL OR location_code = %(loc)s",
        where,
    ).fetchone()
    findings = _rows(
        conn.execute(
            "SELECT kind, count(DISTINCT invoice_number) AS cases, sum(overpayment) AS overpayment"
            " FROM agent.findings WHERE %(loc)s::text IS NULL OR location_code = %(loc)s"
            " GROUP BY kind ORDER BY 3 DESC",
            where,
        )
    )
    by_supplier = _rows(
        conn.execute(
            "SELECT supplier_code, supplier_name, count(DISTINCT (kind, invoice_number)) AS cases,"
            " sum(overpayment) AS overpayment FROM agent.findings"
            " WHERE %(loc)s::text IS NULL OR location_code = %(loc)s GROUP BY 1, 2 ORDER BY 4 DESC",
            where,
        )
    )
    return {
        "invoices": totals[0],
        "purchases_total": totals[1],
        "period": {"from": totals[2], "to": totals[3]},
        "under_question": sum((f["overpayment"] for f in findings), Decimal(0)),
        "findings_by_kind": findings,
        "findings_by_supplier": by_supplier,
        "price_changes": price_changes(conn, limit=5, location=location),
        "contract_changes": contract_changes(conn),
    }


def price_changes(
    conn: psycopg.Connection, group_code: str | None = None, limit: int | None = None, location: str | None = None
) -> list[dict]:
    """Зміна середньої ціни товару: перший місяць закупівлі → останній (без ПДВ), за спаданням зростання."""
    sql = """
        WITH monthly AS (
            SELECT l.product_code, l.product_name, l.group_name, date_trunc('month', l.invoice_date)::date AS month,
                   sum(l.amount) / nullif(sum(l.qty), 0) AS avg_price
            FROM agent.invoice_lines l
            JOIN agent.products p ON p.product_code = l.product_code
            WHERE l.kind = 'goods' AND (%(group)s::text IS NULL OR p.group_code = %(group)s)
              AND (%(loc)s::text IS NULL OR l.location_code = %(loc)s)
            GROUP BY 1, 2, 3, 4
        ), ends AS (
            SELECT product_code, product_name, group_name,
                   (array_agg(avg_price ORDER BY month))[1] AS first_price,
                   (array_agg(avg_price ORDER BY month DESC))[1] AS last_price,
                   min(month) AS first_month, max(month) AS last_month
            FROM monthly GROUP BY 1, 2, 3
        )
        SELECT product_code, product_name, group_name, first_month, last_month,
               round(first_price, 2) AS first_price, round(last_price, 2) AS last_price,
               round((last_price - first_price) / first_price * 100, 1) AS change_pct
        FROM ends WHERE first_month < last_month
        ORDER BY change_pct DESC
    """
    rows = _rows(conn.execute(sql, {"group": group_code, "loc": location}))
    return rows[:limit] if limit else rows


def price_history(conn: psycopg.Connection, product_code: str) -> dict:
    """Помісячна ціна товару (без ПДВ): середня, мінімум, максимум, скільки разів замовляли — за постачальниками."""
    rows = _rows(
        conn.execute(
            """
        SELECT date_trunc('month', invoice_date)::date AS month, supplier_code,
               round(sum(amount) / nullif(sum(qty), 0), 2) AS avg_price, min(price) AS min_price,
               max(price) AS max_price, count(*) AS deliveries, sum(qty) AS qty
        FROM agent.invoice_lines WHERE product_code = %s AND kind = 'goods'
        GROUP BY 1, 2 ORDER BY 1, 2
        """,
            (product_code,),
        )
    )
    product = conn.execute(
        "SELECT product_name, unit, group_name, category_name FROM agent.products WHERE product_code = %s",
        (product_code,),
    ).fetchone()
    contract = _rows(
        conn.execute(
            "SELECT supplier_code, version, effective_from, effective_to, price, prices_include_vat"
            " FROM agent.contract_prices WHERE product_code = %s ORDER BY effective_from",
            (product_code,),
        )
    )
    return {
        "product_code": product_code,
        "product_name": product[0] if product else None,
        "unit": product[1] if product else None,
        "group": product[2] if product else None,
        "category": product[3] if product else None,
        "months": rows,
        "contract_prices": contract,
    }


def spend(conn: psycopg.Connection, by: str, location: str | None = None) -> list[dict]:
    """Витрати за місяцями (без ПДВ) у розрізі: location | category | supplier | group."""
    column = {
        "location": "location_name",
        "category": "category_name",
        "supplier": "supplier_name",
        "group": "group_name",
    }[by]
    return _rows(
        conn.execute(
            f"""
        SELECT date_trunc('month', invoice_date)::date AS month, coalesce({column}, '—') AS name,
               round(sum(amount), 2) AS amount
        FROM agent.invoice_lines WHERE %(loc)s::text IS NULL OR location_code = %(loc)s
        GROUP BY 1, 2 ORDER BY 1, 3 DESC
        """,  # noqa: S608 — column вибирається зі словника вище, а не з введення користувача
            {"loc": location},
        )
    )


def new_items(conn: psycopg.Connection) -> list[dict]:
    """Товари, яких не було в перший місяць: коли й де з'явилися вперше."""
    return _rows(
        conn.execute(
            """
        WITH first AS (
            SELECT coalesce(product_code, written_name) AS item, min(product_name) AS product_name,
                   min(written_name) AS written_name, min(supplier_code) AS supplier_code,
                   min(invoice_date) AS first_date
            FROM agent.invoice_lines WHERE kind = 'goods' GROUP BY 1
        )
        SELECT * FROM first
        WHERE first_date >= (SELECT date_trunc('month', min(invoice_date)) + interval '1 month' FROM agent.invoices)
        ORDER BY first_date
        """
        )
    )


def supplier_comparison(conn: psycopg.Connection) -> list[dict]:
    """Той самий товар у різних постачальників: середня ціна без ПДВ і «що реально платимо» з ПДВ.

    Порівнювати треба ціну з ПДВ: у неплатника (ФОП) цифра може бути вищою, а платимо ми менше.
    Ставка — своя в кожному рядку (у різних країн і товарів вона різна).
    """
    return _rows(
        conn.execute(
            """
        SELECT l.product_code, l.product_name, l.supplier_code, l.supplier_name, s.vat_payer,
               round(sum(l.amount) / nullif(sum(l.qty), 0), 2) AS avg_price,
               round(sum(l.amount * CASE WHEN s.vat_payer THEN 1 + l.vat_rate / 100 ELSE 1 END)
                     / nullif(sum(l.qty), 0), 2) AS avg_price_with_vat,
               count(*) AS deliveries
        FROM agent.invoice_lines l
        JOIN agent.suppliers s ON s.supplier_code = l.supplier_code
        WHERE l.kind = 'goods' AND l.product_code IN (
            SELECT product_code FROM agent.invoice_lines WHERE product_code IS NOT NULL
            GROUP BY 1 HAVING count(DISTINCT supplier_code) > 1)
        GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 7
        """
        )
    )


def contract_changes(conn: psycopg.Connection) -> list[dict]:
    """Підсумок порівняння редакцій договорів за постачальниками: скільки змін 🟢🔴⚪."""
    return _rows(
        conn.execute(
            """
        SELECT s.code AS supplier_code, s.name AS supplier_name,
               (cc.result -> 'counts' ->> 'good')::int AS good,
               (cc.result -> 'counts' ->> 'bad')::int AS bad,
               (cc.result -> 'counts' ->> 'neutral')::int AS neutral
        FROM core.contract_comparisons cc
        JOIN core.contracts c ON c.id = cc.new_contract_id
        JOIN core.suppliers s ON s.id = c.supplier_id
        ORDER BY 4 DESC
        """
        )
    )


def findings_list(conn: psycopg.Connection, location: str | None = None) -> list[dict]:
    """Усі розбіжності з джерелами: накладна (і її файл), рядок, акт, пункт договору."""
    return _rows(
        conn.execute(
            """
        SELECT f.id, f.kind, i.number AS invoice_number, i.invoice_date, s.code AS supplier_code,
               s.name AS supplier_name, l.name AS location_name, f.line_no, a.number AS act_number,
               c.number AS contract_number, c.version AS contract_version, f.clause_no,
               f.expected, f.actual, f.overpayment, i.document_id AS invoice_document_id,
               a.document_id AS act_document_id, c.document_id AS contract_document_id
        FROM core.findings f
        JOIN core.invoices i ON i.id = f.invoice_id
        JOIN core.suppliers s ON s.id = i.supplier_id
        JOIN core.locations l ON l.id = i.location_id
        LEFT JOIN core.acts a ON a.id = f.act_id
        LEFT JOIN core.contracts c ON c.id = f.contract_id
        WHERE %(loc)s::text IS NULL OR l.code = %(loc)s
        ORDER BY f.overpayment DESC
        """,
            {"loc": location},
        )
    )
