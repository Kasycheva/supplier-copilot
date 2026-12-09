"""Проверка SQL агента: разрешённое проходит, опасное — нет (до того, как запрос попадёт в базу)."""

import pytest

from supplier_copilot.agent.sql_guard import MAX_ROWS, UnsafeSQL, check_sql

VIEWS = {"invoice_lines", "invoices", "products", "suppliers", "contract_prices"}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT supplier_code, sum(amount) FROM agent.invoice_lines GROUP BY supplier_code",
        "SELECT * FROM agent.invoices WHERE invoice_date >= '2026-03-01' ORDER BY total DESC",
        "WITH m AS (SELECT date_trunc('month', invoice_date) AS m, sum(total) t FROM agent.invoices GROUP BY 1) "
        "SELECT * FROM m",
        "SELECT p.product_name, avg(l.price) FROM agent.invoice_lines l JOIN agent.products p "
        "ON p.product_code = l.product_code GROUP BY 1",
        "SELECT to_char(invoice_date, 'YYYY-MM'), count(*) FROM agent.invoices GROUP BY 1",
        "SELECT supplier_code FROM agent.invoices UNION SELECT supplier_code FROM agent.suppliers",
        "SELECT 1 -- DELETE FROM core.invoices",  # слово DELETE в комментарии — не команда
    ],
)
def test_allowed(sql):
    safe = check_sql(sql, VIEWS)
    assert safe.endswith(f"LIMIT {MAX_ROWS + 1}")


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("DELETE FROM agent.invoices", "SELECT"),
        ("UPDATE agent.invoices SET total = 0", "SELECT"),
        ("DROP VIEW agent.invoices", "SELECT"),
        ("SELECT 1; DELETE FROM core.invoices", "ровно один"),
        ("SELECT * FROM core.invoices", "недоступна"),
        ("SELECT * FROM invoices", "недоступна"),  # без схемы — не пройдёт мимо проверки
        ("SELECT * FROM pg_catalog.pg_roles", "недоступна"),
        ("SELECT * FROM agent.invoices i JOIN core.documents d ON d.id = i.invoice_id", "недоступна"),
        ("SELECT pg_sleep(10)", "не разрешена"),
        ("SELECT pg_read_file('/etc/passwd')", "не разрешена"),
        ("SELECT set_config('statement_timeout', '0', false)", "не разрешена"),
        ("SELECT * INTO agent.copy FROM agent.invoices", "Запрещённая"),
        ("WITH d AS (DELETE FROM agent.invoices RETURNING *) SELECT * FROM d", "Запрещённая"),
        ("SELECT * FROM (SELECT * FROM core.suppliers) s", "недоступна"),
        ("this is not sql at all", "."),
    ],
)
def test_rejected(sql, reason):
    with pytest.raises(UnsafeSQL, match=reason):
        check_sql(sql, VIEWS)
