"""Набір даних клієнта як контекст роботи: профіль компанії, мовний пакет і його база.

Кожен набір (data/<набір>/) живе в окремій базі того самого проєкту Neon: дані клієнтів не змішуються,
а ролі (sc_app, sc_agent, sc_limits) і їхні паролі спільні. Назва бази підставляється в рядок
підключення з .env: DATASET_DATABASES={"en":"copilot_en"}. Лічильники лімітів запитів — завжди
в основній базі: це спільний захист сервера, а не дані клієнта.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Literal
from urllib.parse import urlparse, urlunparse

import psycopg

from supplier_copilot.company import company_profile
from supplier_copilot.config import Settings
from supplier_copilot.datagen.models import Company
from supplier_copilot.lang import Lang, get_lang

Role = Literal["owner", "direct", "app", "agent", "limits"]

# Роль → поле налаштувань (і змінна .env) з її рядком підключення
ROLE_SETTINGS: dict[Role, str] = {
    "owner": "database_url",
    "direct": "database_url_direct",
    "app": "database_url_app",
    "agent": "database_url_agent",
    "limits": "database_url_limits",
}


class DatabaseNotConfigured(RuntimeError):
    """У backend/.env немає потрібного рядка підключення."""


class UnknownDataset(ValueError):
    """Набору немає в DATASETS."""


def with_database(url: str, database: str) -> str:
    """Той самий сервер і користувач, інша база: міняється лише шлях у рядку підключення."""
    return urlunparse(urlparse(url)._replace(path=f"/{database}"))


def database_url(settings: Settings, role: Role, dataset: str | None = None) -> str:
    value = getattr(settings, ROLE_SETTINGS[role])
    if value is None:
        raise DatabaseNotConfigured(f"У backend/.env не задано {ROLE_SETTINGS[role].upper()}")
    url = value.get_secret_value()
    if role == "limits":
        return url
    name = settings.dataset_databases.get(dataset or settings.dataset)
    return with_database(url, name) if name else url


@dataclass
class Scope:
    settings: Settings
    dataset: str

    @classmethod
    def of(cls, settings: Settings, dataset: str | None = None) -> Scope:
        dataset = dataset or settings.dataset
        if dataset not in {settings.dataset, *settings.datasets}:
            raise UnknownDataset(f"Невідомий набір даних: {dataset}")
        return cls(settings, dataset)

    @cached_property
    def company(self) -> Company:
        return company_profile(self.dataset)

    @cached_property
    def lang(self) -> Lang:
        return get_lang(self.company.language)

    def url(self, role: Role = "app") -> str:
        return database_url(self.settings, role, self.dataset)

    def connect(self, role: Role = "app", **kwargs) -> psycopg.Connection:
        return psycopg.connect(self.url(role), **kwargs)
