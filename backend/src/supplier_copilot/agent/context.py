"""Что агент знает о данных: описание витрин agent.* (из самой базы), поставщики, объекты, категории.

Описание читается из базы, а не пишется руками: добавили витрину или колонку — агент узнает сам.
"""

from __future__ import annotations

from dataclasses import dataclass

import psycopg


@dataclass
class AgentContext:
    views: dict[str, str]  # имя витрины → её описание для модели
    reference: str  # поставщики, объекты, категории — чтобы модель писала правильные коды

    @property
    def view_names(self) -> set[str]:
        return set(self.views)

    def schema_text(self) -> str:
        return "\n\n".join(self.views.values())


def load_context(conn: psycopg.Connection) -> AgentContext:
    """conn — подключение под ролью агента: он видит ровно то, что ему разрешено."""
    rows = conn.execute(
        """
        SELECT c.relname, obj_description(c.oid, 'pg_class'),
               string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod), ', ' ORDER BY a.attnum)
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        WHERE n.nspname = 'agent' AND c.relkind = 'v'
        GROUP BY c.relname, c.oid
        ORDER BY c.relname
        """
    ).fetchall()
    views = {name: f"agent.{name}: {comment or ''}\n  columns: {columns}" for name, comment, columns in rows}

    suppliers = conn.execute(
        "SELECT supplier_code, supplier_name, vat_payer FROM agent.suppliers ORDER BY 1"
    ).fetchall()
    locations = conn.execute("SELECT location_code, location_name FROM agent.locations ORDER BY 1").fetchall()
    categories = conn.execute("SELECT DISTINCT category_code, category_name FROM agent.products ORDER BY 1").fetchall()
    # Справочник небольшой (десятки товаров) — даём модели целиком, чтобы она фильтровала по коду, а не угадывала имя
    products = conn.execute("SELECT product_code, product_name, unit, category_code FROM agent.products ORDER BY 1")
    reference = (
        "Suppliers: "
        + "; ".join(f"{c} = {n}{'' if vat else ' (NOT a VAT payer)'}" for c, n, vat in suppliers)
        + "\nLocations: "
        + "; ".join(f"{c} = {n}" for c, n in locations)
        + "\nCategories: "
        + "; ".join(f"{c} = {n}" for c, n in categories)
        + "\nProducts (product_code = name, unit, category): "
        + "; ".join(f"{c} = {n}, {u}, {cat}" for c, n, u, cat in products.fetchall())
    )
    return AgentContext(views=views, reference=reference)
