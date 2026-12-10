"""Налаштування вітрини та довідники для інтерфейсу.

GET /api/config   — публічна версія чи локальна, чи дозволене завантаження, кнопка зв'язку, набір даних, валюта
GET /api/catalog  — постачальники, об'єкти, товари, місяці (для фільтрів)
"""

from __future__ import annotations

from fastapi import APIRouter

from supplier_copilot.api.deps import ScopeDep, SettingsDep, connect
from supplier_copilot.company import company_profile
from supplier_copilot.invoices import browse

router = APIRouter(tags=["meta"])


@router.get("/api/config")
def config(settings: SettingsDep, scope: ScopeDep) -> dict:
    company = scope.company
    datasets = [settings.dataset, *(d for d in settings.datasets if d != settings.dataset)]
    return {
        "environment": settings.environment,
        "allow_uploads": settings.allow_uploads,
        "contact_url": settings.contact_url,
        "dataset": scope.dataset,
        "company": company.short_name,
        "language": company.language,
        "currency": company.currency,
        "currency_symbol": company.currency_symbol,
        "vat_rate": str(company.vat_rate),
        "vat_by_line": company.vat_by_line,
        "period": {"start": company.period.start.isoformat(), "end": company.period.end.isoformat()},
        "datasets": [
            {
                "code": d,
                "company": company_profile(d).short_name,
                "language": company_profile(d).language,
                "currency": company_profile(d).currency,
            }
            for d in datasets
        ],
    }


@router.get("/api/catalog")
def catalog(scope: ScopeDep) -> dict:
    with connect(scope) as conn:
        return browse.catalog(conn)
