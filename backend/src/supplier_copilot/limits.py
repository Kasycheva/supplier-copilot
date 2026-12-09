"""Ліміт запитів до агента на відвідувача (захист безкоштовної квоти моделі в публічній версії).

Лічильники — у service.rate_limits під окремою роллю sc_limits (у неї немає доступу до даних).
Відвідувач визначається за хешем IP: сама адреса не зберігається.
"""

from __future__ import annotations

import hashlib

import psycopg

from supplier_copilot.config import Settings


def client_key(ip: str, settings: Settings) -> str:
    return hashlib.sha256(f"{settings.rate_limit_salt}:{ip}".encode()).hexdigest()[:32]


def take(key: str, settings: Settings) -> tuple[bool, int]:
    """Зараховує запит. Повертає (чи дозволено, скільки лишилося в цю годину)."""
    if settings.database_url_limits is None:
        return True, settings.agent_requests_per_hour  # локально без бази лімітів — без обмеження
    with psycopg.connect(settings.database_url_limits.get_secret_value(), autocommit=True) as conn:
        used = conn.execute(
            "INSERT INTO service.rate_limits (client_key, window_start, requests)"
            " VALUES (%s, date_trunc('hour', now()), 1)"
            " ON CONFLICT (client_key, window_start) DO UPDATE SET requests = service.rate_limits.requests + 1"
            " RETURNING requests",
            (key,),
        ).fetchone()[0]
        # Старі вікна більше не потрібні: лічильники не накопичуються безкінечно
        conn.execute("DELETE FROM service.rate_limits WHERE window_start < now() - interval '1 day'")
    limit = settings.agent_requests_per_hour
    return used <= limit, max(0, limit - used)
