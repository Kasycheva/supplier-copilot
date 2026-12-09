"""Проверка SQL, который написала модель, ДО выполнения.

Защита в несколько слоёв (каждый закрывает то, что мог пропустить предыдущий):
1. Этот модуль: запрос разбирается в дерево (sqlglot) — разрешён ровно один SELECT,
   только витрины agent.*, только известные безопасные функции.
2. Роль базы sc_agent: только чтение, только схема agent, запрос не дольше 5 секунд.
3. Ограничение строк: результат обрезается до MAX_ROWS.

Проверка по дереву, а не по тексту: «DELETE» в комментарии или строке не обманет,
а настоящий DELETE не спрячется за необычным написанием.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

MAX_ROWS = 50

# Узлы, которых в запросе агента быть не может ни на каком уровне вложенности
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

# Функции, которые sqlglot не знает (Anonymous), разрешены только из этого списка.
# Опасные функции Postgres (pg_sleep, pg_read_file, set_config, dblink, lo_import…) сюда не входят.
ALLOWED_UNKNOWN_FUNCTIONS = {"to_char", "date_part", "make_date", "age", "justify_days"}


class UnsafeSQL(ValueError):
    """Запрос не прошёл проверку. Текст ошибки возвращается модели, чтобы она исправила запрос."""


def check_sql(sql: str, allowed_views: set[str]) -> str:
    """Возвращает безопасный текст запроса с ограничением строк или бросает UnsafeSQL."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"SQL не разбирается: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQL("Разрешён ровно один запрос")
    root = statements[0]
    if not isinstance(root, exp.Query):
        raise UnsafeSQL("Разрешён только SELECT")
    for node in root.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQL(f"Запрещённая операция: {node.key.upper()}")

    cte_names = {cte.alias_or_name for cte in root.find_all(exp.CTE)}
    for table in root.find_all(exp.Table):
        if table.name in cte_names and not table.db:
            continue
        if table.db != "agent" or table.name not in allowed_views:
            full = f"{table.db}.{table.name}" if table.db else table.name
            raise UnsafeSQL(
                f"Таблица {full} недоступна. Разрешены только: agent.{', agent.'.join(sorted(allowed_views))}"
            )

    for func in root.find_all(exp.Anonymous):
        if func.name.lower() not in ALLOWED_UNKNOWN_FUNCTIONS:
            raise UnsafeSQL(f"Функция {func.name} не разрешена")

    body = root.sql(dialect="postgres")
    return f"SELECT * FROM ({body}) AS agent_query LIMIT {MAX_ROWS + 1}"
