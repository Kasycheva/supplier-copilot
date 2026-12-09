"""Администрирование базы: роли, миграции, справочники. Работает по прямой строке (DATABASE_URL_DIRECT)."""

from __future__ import annotations

import hashlib
import secrets
from pathlib import Path
from urllib.parse import quote, urlparse, urlunparse

import psycopg
from psycopg import sql

from supplier_copilot.config import BACKEND_DIR, Settings
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.db.envfile import set_env_values

MIGRATIONS = Path(__file__).parent / "migrations"
ENV_FILE = BACKEND_DIR / ".env"
DATA_ROOT = BACKEND_DIR.parent / "data"

# Роль базы → переменная .env с её строкой подключения (pooled)
ROLES = {"sc_app": "DATABASE_URL_APP", "sc_agent": "DATABASE_URL_AGENT", "sc_limits": "DATABASE_URL_LIMITS"}


def _require(value, name: str) -> str:
    if value is None:
        raise SystemExit(f"В backend/.env не задано {name}")
    return value.get_secret_value()


def direct_url(settings: Settings) -> str:
    url = _require(settings.database_url_direct, "DATABASE_URL_DIRECT")
    if "-pooler" in (urlparse(url).hostname or ""):
        raise SystemExit("DATABASE_URL_DIRECT указывает на pooled-адрес; для администрирования нужен прямой")
    return url


def url_for_role(base_url: str, role: str, password: str) -> str:
    """Та же база и тот же хост, но другой пользователь и пароль."""
    u = urlparse(base_url)
    netloc = f"{role}:{quote(password, safe='')}@{u.hostname}" + (f":{u.port}" if u.port else "")
    return urlunparse(u._replace(netloc=netloc))


# ---------- роли ----------


def ensure_roles(settings: Settings) -> list[str]:
    """Создаёт недостающие роли. Если строки роли нет в .env, задаёт новый пароль и записывает строку.

    Пароли нигде не печатаются: только в .env.
    """
    pooled = _require(settings.database_url, "DATABASE_URL")
    have = {
        "DATABASE_URL_APP": settings.database_url_app,
        "DATABASE_URL_AGENT": settings.database_url_agent,
        "DATABASE_URL_LIMITS": settings.database_url_limits,
    }
    report, new_values = [], {}
    with psycopg.connect(direct_url(settings), autocommit=True) as conn:
        for role, env_key in ROLES.items():
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            if exists and have[env_key] is not None:
                report.append(f"{role}: есть")
                continue
            password = secrets.token_urlsafe(32)
            verb = "ALTER ROLE {} WITH LOGIN PASSWORD {}" if exists else "CREATE ROLE {} WITH LOGIN PASSWORD {}"
            conn.execute(sql.SQL(verb).format(sql.Identifier(role), sql.Literal(password)))
            new_values[env_key] = url_for_role(pooled, role, password)
            report.append(f"{role}: {'новый пароль' if exists else 'создана'}, строка записана в .env ({env_key})")
    if new_values:
        set_env_values(ENV_FILE, new_values)
    return report


# ---------- миграции ----------


def _checksum(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def migrate(settings: Settings) -> list[str]:
    """Применяет новые файлы migrations/NNN_*.sql по порядку, каждый в своей транзакции.

    Уже применённый файл менять нельзя: при несовпадении отпечатка — ошибка (новое изменение = новый файл).
    """
    report = []
    with psycopg.connect(direct_url(settings)) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
            " filename text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        conn.commit()
        applied = dict(conn.execute("SELECT filename, checksum FROM public.schema_migrations").fetchall())
        for path in sorted(MIGRATIONS.glob("*.sql")):
            text = path.read_text(encoding="utf-8")
            if path.name in applied:
                if applied[path.name] != _checksum(text):
                    raise SystemExit(f"{path.name} изменён после применения. Создайте новую миграцию.")
                continue
            with conn.transaction():
                conn.execute(text)
                conn.execute(
                    "INSERT INTO public.schema_migrations (filename, checksum) VALUES (%s, %s)",
                    (path.name, _checksum(text)),
                )
            report.append(f"применена {path.name}")
    return report or ["новых миграций нет"]


# ---------- очистка загруженных документов ----------

# Порядок важен: сначала то, что ссылается на другие таблицы
DOCUMENT_TABLES = [
    "findings",
    "contract_comparisons",
    "act_lines",
    "acts",
    "invoice_lines",
    "invoices",
    "price_notices",
    "contract_prices",
    "contract_clauses",
    "contracts",
    "documents",
]


def reset_documents(settings: Settings) -> list[str]:
    """Удаляет загруженные документы и всё, что из них посчитано (накладные, договоры, акты, расхождения).

    Справочники (поставщики, товары, синонимы), роли и структура базы остаются.
    Нужно, чтобы заново загрузить перегенерированный набор.
    """
    url = _require(settings.database_url_app, "DATABASE_URL_APP")
    report = []
    with psycopg.connect(url) as conn, conn.transaction():
        for table in DOCUMENT_TABLES:
            n = conn.execute(sql.SQL("DELETE FROM core.{}").format(sql.Identifier(table))).rowcount
            report.append(f"core.{table}: удалено {n}")
    return report


# ---------- таблицы LangGraph ----------


def checkpoints(settings: Settings) -> list[str]:
    """Создаёт таблицы сохранения пауз LangGraph в схеме graph (владельцем, по прямой строке).

    Права для sc_app выдаются автоматически (ALTER DEFAULT PRIVILEGES в миграции 004).
    """
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row

    with psycopg.connect(
        direct_url(settings), autocommit=True, row_factory=dict_row, options="-c search_path=graph"
    ) as conn:
        PostgresSaver(conn).setup()
        tables = conn.execute(
            "SELECT count(*) AS n FROM information_schema.tables WHERE table_schema = 'graph'"
        ).fetchone()["n"]
    return [f"таблиц LangGraph в схеме graph: {tables}"]


# ---------- справочники ----------


def seed(settings: Settings, dataset: str = "ua") -> list[str]:
    """Загружает справочники из data/<набор>/*.yaml. Повторный запуск обновляет, а не дублирует."""
    ds = load_dataset(DATA_ROOT / dataset)
    url = _require(settings.database_url_app, "DATABASE_URL_APP (сначала: roles)")
    with psycopg.connect(url) as conn, conn.transaction():
        for loc in ds.company.locations:
            conn.execute(
                "INSERT INTO core.locations (code, name, address) VALUES (%s, %s, %s)"
                " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, address = EXCLUDED.address",
                (loc.code, loc.name, loc.address),
            )
        for s in ds.suppliers:
            conn.execute(
                "INSERT INTO core.suppliers (code, name, doc_prefix, vat_payer, edrpou, iban, address)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, doc_prefix = EXCLUDED.doc_prefix,"
                " vat_payer = EXCLUDED.vat_payer, edrpou = EXCLUDED.edrpou, iban = EXCLUDED.iban,"
                " address = EXCLUDED.address",
                (s.code, s.name, s.doc_prefix, s.vat_payer, s.edrpou, s.iban, s.address),
            )
        for cat in ds.catalog.categories:
            conn.execute(
                "INSERT INTO core.categories (code, name) VALUES (%s, %s)"
                " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name",
                (cat.code, cat.name),
            )
            for g in cat.groups:
                conn.execute(
                    "INSERT INTO core.product_groups (code, name, category_id)"
                    " VALUES (%s, %s, (SELECT id FROM core.categories WHERE code = %s))"
                    " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, category_id = EXCLUDED.category_id",
                    (g.code, g.name, cat.code),
                )
        for p in ds.catalog.products:
            conn.execute(
                "INSERT INTO core.products (code, name, unit, group_id)"
                " VALUES (%s, %s, %s, (SELECT id FROM core.product_groups WHERE code = %s))"
                " ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, unit = EXCLUDED.unit,"
                " group_id = EXCLUDED.group_id",
                (p.code, p.name, p.unit, p.group),
            )
        # Синонимы: эталонное название и общие написания (без поставщика) + как пишет каждый поставщик
        synonyms = [(p.code, None, name) for p in ds.catalog.products for name in [p.name, *p.synonyms]]
        synonyms += [(item.product, s.code, item.name) for s in ds.suppliers for item in s.spec]
        for product, supplier, name in synonyms:
            conn.execute(
                "INSERT INTO core.product_synonyms (product_id, supplier_id, synonym)"
                " VALUES ((SELECT id FROM core.products WHERE code = %s),"
                " (SELECT id FROM core.suppliers WHERE code = %s), %s)"
                " ON CONFLICT DO NOTHING",
                (product, supplier, name),
            )
        counts = {
            table: conn.execute(sql.SQL("SELECT count(*) FROM core.{}").format(sql.Identifier(table))).fetchone()[0]
            for table in ("locations", "suppliers", "categories", "product_groups", "products", "product_synonyms")
        }
    return [f"{table}: {n}" for table, n in counts.items()]


def status(settings: Settings) -> list[str]:
    with psycopg.connect(direct_url(settings)) as conn:
        version = conn.execute("SHOW server_version").fetchone()[0]
        exists = conn.execute("SELECT to_regclass('public.schema_migrations') IS NOT NULL").fetchone()[0]
        applied = conn.execute("SELECT filename FROM public.schema_migrations ORDER BY 1").fetchall() if exists else []
        roles = [r[0] for r in conn.execute("SELECT rolname FROM pg_roles WHERE rolname LIKE 'sc\\_%' ORDER BY 1")]
        views = conn.execute("SELECT count(*) FROM information_schema.views WHERE table_schema = 'agent'").fetchone()[0]
    pending = [p.name for p in sorted(MIGRATIONS.glob("*.sql")) if (p.name,) not in applied]
    return [
        f"Postgres {version}",
        f"миграции применены: {', '.join(a[0] for a in applied) or 'нет'}",
        f"ждут применения: {', '.join(pending) or 'нет'}",
        f"роли: {', '.join(roles) or 'нет'}",
        f"витрин для агента: {views}",
    ]
