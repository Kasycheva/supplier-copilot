"""Перевірка SQL, який написала модель, ДО виконання.

Захист у кілька шарів (кожен закриває те, що міг пропустити попередній):
1. Цей модуль: запит розбирається на дерево (sqlglot) — дозволено рівно один SELECT,
   лише вітрини agent.*, лише відомі безпечні функції.
2. Роль бази sc_agent: лише читання, лише схема agent, запит не довше 5 секунд.
3. Обмеження рядків: результат обрізається до MAX_ROWS.

Перевірка за деревом, а не за текстом: «DELETE» у коментарі чи рядку не обдурить,
а справжній DELETE не сховається за незвичним написанням.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

MAX_ROWS = 50

# Вузли, яких у запиті агента не може бути на жодному рівні вкладеності
FORBIDDEN = tuple(
    getattr(exp, name)
    for name in (
        "Insert",
        "Update",
        "Delete",
        "Merge",
        "Create",
        "Drop",
        "Alter",
        "Command",
        "Into",
        "Set",
        "Transaction",
        "Commit",
        "Rollback",
        "Grant",
        "Copy",
        "Lock",
        "TruncateTable",
    )
    if hasattr(exp, name)
)

# Функції, яких sqlglot не знає (Anonymous), дозволені лише з цього списку.
# Небезпечні функції Postgres (pg_sleep, pg_read_file, set_config, dblink, lo_import…) сюди не входять.
ALLOWED_UNKNOWN_FUNCTIONS = {"to_char", "date_part", "make_date", "age", "justify_days"}


class UnsafeSQL(ValueError):
    """Запит не пройшов перевірку. Текст помилки повертається моделі, щоб вона виправила запит."""


def check_sql(sql: str, allowed_views: set[str]) -> str:
    """Повертає безпечний текст запиту з обмеженням рядків або кидає UnsafeSQL."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"SQL не розбирається: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQL("Дозволено рівно один запит")
    root = statements[0]
    if not isinstance(root, exp.Query):
        raise UnsafeSQL("Дозволено лише SELECT")
    for node in root.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQL(f"Заборонена операція: {node.key.upper()}")

    cte_names = {cte.alias_or_name for cte in root.find_all(exp.CTE)}
    for table in root.find_all(exp.Table):
        if table.name in cte_names and not table.db:
            continue
        if table.db != "agent" or table.name not in allowed_views:
            full = f"{table.db}.{table.name}" if table.db else table.name
            raise UnsafeSQL(
                f"Таблиця {full} недоступна. Дозволені лише: agent.{', agent.'.join(sorted(allowed_views))}"
            )

    for func in root.find_all(exp.Anonymous):
        if func.name.lower() not in ALLOWED_UNKNOWN_FUNCTIONS:
            raise UnsafeSQL(f"Функція {func.name} не дозволена")

    body = root.sql(dialect="postgres")
    return f"SELECT * FROM ({body}) AS agent_query LIMIT {MAX_ROWS + 1}"
