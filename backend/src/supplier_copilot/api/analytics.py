"""API аналітики та джерел.

GET /api/analytics/overview                 — перший екран: під питанням, подорожчання, договори
GET /api/analytics/findings                 — усі розбіжності з посиланнями на документи
GET /api/analytics/prices/{product_code}    — ціна товару за місяцями + договірні ціни
GET /api/analytics/price-changes?group=     — зміна цін (перший → останній місяць)
GET /api/analytics/spend?by=location        — витрати за місяцями: location | category | supplier | group
GET /api/analytics/new-items                — товари, що з'явилися після першого місяця
GET /api/analytics/suppliers/compare        — той самий товар у різних постачальників
GET /api/documents/{id}                     — сам документ (PDF/фото), щоб відкрити джерело
"""

from __future__ import annotations

from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from supplier_copilot.analytics import queries
from supplier_copilot.company import vat_rate
from supplier_copilot.config import Settings, get_settings

router = APIRouter(tags=["analytics"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _connect(settings: Settings) -> psycopg.Connection:
    if settings.database_url_app is None:
        raise HTTPException(503, "База не налаштована")
    return psycopg.connect(settings.database_url_app.get_secret_value())


@router.get("/api/analytics/overview")
def overview(settings: SettingsDep) -> dict:
    with _connect(settings) as conn:
        return queries.overview(conn)


@router.get("/api/analytics/findings")
def findings(settings: SettingsDep) -> list[dict]:
    with _connect(settings) as conn:
        return queries.findings_list(conn)


@router.get("/api/analytics/prices/{product_code}")
def price_history(product_code: str, settings: SettingsDep) -> dict:
    with _connect(settings) as conn:
        result = queries.price_history(conn, product_code.upper())
    if result["product_name"] is None:
        raise HTTPException(404, "Такого товару немає в довіднику")
    return result


@router.get("/api/analytics/price-changes")
def price_changes(settings: SettingsDep, group: str | None = None) -> list[dict]:
    with _connect(settings) as conn:
        return queries.price_changes(conn, group.upper() if group else None)


@router.get("/api/analytics/spend")
def spend(settings: SettingsDep, by: Literal["location", "category", "supplier", "group"] = "location") -> list[dict]:
    with _connect(settings) as conn:
        return queries.spend(conn, by)


@router.get("/api/analytics/new-items")
def new_items(settings: SettingsDep) -> list[dict]:
    with _connect(settings) as conn:
        return queries.new_items(conn)


@router.get("/api/analytics/suppliers/compare")
def supplier_comparison(settings: SettingsDep) -> list[dict]:
    with _connect(settings) as conn:
        return queries.supplier_comparison(conn, vat_rate(settings.dataset))


@router.get("/api/documents/{document_id}")
def document(document_id: int, settings: SettingsDep) -> Response:
    with _connect(settings) as conn:
        row = conn.execute(
            "SELECT content, mime_type, file_name FROM core.documents WHERE id = %s", (document_id,)
        ).fetchone()
    if row is None or row[0] is None:
        raise HTTPException(404, "Документ не знайдено")
    name = row[2].rsplit("/", 1)[-1]
    return Response(
        content=bytes(row[0]),
        media_type=row[1] or "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{name}"'},
    )
