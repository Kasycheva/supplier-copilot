"""Спільні залежності API: налаштування й набір даних запиту.

Набір даних інтерфейс передає заголовком X-Dataset (або параметром ?dataset= — для посилань на документи,
які відкриваються в новій вкладці без заголовків). Не вказано — набір за замовчуванням (DATASET).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

import psycopg
from fastapi import Depends, Header, HTTPException, Query, Request

from supplier_copilot import limits
from supplier_copilot.config import Settings, get_settings
from supplier_copilot.scope import DatabaseNotConfigured, Role, Scope, UnknownDataset

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_scope(
    settings: SettingsDep,
    x_dataset: Annotated[str | None, Header()] = None,
    dataset: Annotated[str | None, Query(max_length=20)] = None,
) -> Scope:
    try:
        return Scope.of(settings, x_dataset or dataset)
    except UnknownDataset as e:
        raise HTTPException(400, str(e)) from e


ScopeDep = Annotated[Scope, Depends(get_scope)]


def client_ip(request: Request) -> str:
    """Адреса відвідувача. Vercel сам виставляє ці заголовки (заголовки клієнта він перезаписує),
    тому довіряємо їм; без проксі береться адреса сокета."""
    for header in ("x-vercel-forwarded-for", "x-forwarded-for"):
        value = request.headers.get(header)
        if value:
            return value.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce_limit(request: Request, settings: Settings) -> None:
    """Зараховує запит відвідувача до ліміту на годину; перевищено — 429.

    Викликається перед усім, що витрачає квоту моделі (запитання агентові, пошук за змістом, розпізнавання фото).
    """
    allowed, _remaining = limits.take(limits.client_key(client_ip(request), settings), settings)
    if not allowed:
        raise HTTPException(429, "Ліміт запитів на годину вичерпано. Спробуйте пізніше.")


@contextmanager
def connect(scope: Scope, role: Role = "app", **kwargs) -> Iterator[psycopg.Connection]:
    """Підключення до бази набору; немає рядка підключення — 503, а не падіння сервера."""
    try:
        url = scope.url(role)
    except DatabaseNotConfigured as e:
        raise HTTPException(503, "База не налаштована") from e
    with psycopg.connect(url, **kwargs) as conn:
        yield conn
