"""Тести бази в Neon: права ролей і завантажені довідники.

Потрібні рядки підключення в backend/.env. Без них тести пропускаються (наприклад, у GitHub Actions).
Тести лише читають дані або перевіряють, що заборонені дії справді заборонені.
"""

import psycopg
import pytest

from supplier_copilot.config import Settings
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.db.admin import DATA_ROOT

settings = Settings()
pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        not (settings.database_url_agent and settings.database_url_app and settings.database_url_limits),
        reason="немає підключення до бази в backend/.env",
    ),
]


def connect(secret):
    return psycopg.connect(secret.get_secret_value(), connect_timeout=30)


def test_agent_sees_catalog_through_views():
    ds = load_dataset(DATA_ROOT / "ua")
    with connect(settings.database_url_agent) as conn:
        products = conn.execute("SELECT count(*) FROM agent.products").fetchone()[0]
        raw = conn.execute("SELECT count(*) FROM agent.products WHERE category_code = 'RAW'").fetchone()[0]
    assert products == len(ds.catalog.products)
    raw_groups = {g.code for c in ds.catalog.categories if c.code == "RAW" for g in c.groups}
    assert raw == sum(1 for p in ds.catalog.products if p.group in raw_groups)


def test_agent_cannot_read_core_tables():
    with connect(settings.database_url_agent) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM core.products")


def test_agent_cannot_write():
    with connect(settings.database_url_agent) as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("CREATE TEMP TABLE x (id int)")


def test_agent_queries_are_time_limited():
    with connect(settings.database_url_agent) as conn:
        assert conn.execute("SHOW statement_timeout").fetchone()[0] == "5s"
        with pytest.raises(psycopg.errors.QueryCanceled):
            conn.execute("SELECT pg_sleep(6)")


def test_app_cannot_touch_rate_limits():
    with connect(settings.database_url_app) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM service.rate_limits")


def test_limits_role_cannot_read_data():
    with connect(settings.database_url_limits) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM core.suppliers")


def test_synonyms_lead_to_one_product():
    """Різні написання одного борошна знаходяться за нормалізованим ключем і ведуть до одного товару."""
    with connect(settings.database_url_app) as conn:
        rows = conn.execute(
            "SELECT DISTINCT p.code FROM core.product_synonyms s JOIN core.products p ON p.id = s.product_id"
            " WHERE s.synonym_key = ANY(%s)",
            (["борошно пш. в/г 50кг", "мука пшенична в/г, мішок 50 кг", "борошно в/г (50 кг)"],),
        ).fetchall()
    assert rows == [("FLR-WH-HG",)]
