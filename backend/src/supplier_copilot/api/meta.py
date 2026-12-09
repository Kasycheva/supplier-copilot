"""Налаштування вітрини та довідники для інтерфейсу.

GET /api/config   — публічна версія чи локальна, чи дозволене завантаження, кнопка зв'язку, набір даних, валюта
GET /api/catalog  — постачальники, об'єкти, товари, місяці (для фільтрів)
"""

from __future__ import annotations

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from supplier_copilot.company import company_profile
from supplier_copilot.config import Settings, get_settings
from supplier_copilot.invoices import browse

router = APIRouter(tags=["meta"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/api/config")
def config(settings: SettingsDep) -> dict:
    company = company_profile(settings.dataset)
    return {
        "environment": settings.environment,
        "allow_uploads": settings.allow_uploads,
        "contact_url": settings.contact_url,
        "dataset": settings.dataset,
        "company": company.short_name,
        "currency": company.currency,
        "currency_symbol": company.currency_symbol,
        "vat_rate": str(company.vat_rate),
        "datasets": [{"code": settings.dataset, "company": company.short_name, "ready": True}],
    }


@router.get("/api/catalog")
def catalog(settings: SettingsDep) -> dict:
    if settings.database_url_app is None:
        raise HTTPException(503, "База не налаштована")
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        return browse.catalog(conn)
