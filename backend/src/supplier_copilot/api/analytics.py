"""API аналітики та джерел.

GET /api/analytics/overview?location=       — перший екран (location — код об'єкта; без нього всі об'єкти)
GET /api/analytics/findings?location=       — усі розбіжності з посиланнями на документи
GET /api/analytics/prices/{product_code}    — ціна товару за місяцями + договірні ціни
GET /api/analytics/price-changes?group=     — зміна цін (перший → останній місяць)
GET /api/analytics/spend?by=location        — витрати за місяцями: location | category | supplier | group
GET /api/analytics/new-items                — товари, що з'явилися після першого місяця
GET /api/analytics/suppliers/compare        — той самий товар у різних постачальників
GET /api/documents/{id}                     — сам документ (PDF/фото), щоб відкрити джерело
"""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Response

from supplier_copilot.analytics import queries
from supplier_copilot.api.deps import ScopeDep, connect

router = APIRouter(tags=["analytics"])


@router.get("/api/analytics/overview")
def overview(scope: ScopeDep, location: str | None = None) -> dict:
    with connect(scope) as conn:
        return queries.overview(conn, location.upper() if location else None)


@router.get("/api/analytics/findings")
def findings(scope: ScopeDep, location: str | None = None) -> list[dict]:
    with connect(scope) as conn:
        return queries.findings_list(conn, location.upper() if location else None)


@router.get("/api/analytics/prices/{product_code}")
def price_history(product_code: str, scope: ScopeDep) -> dict:
    with connect(scope) as conn:
        result = queries.price_history(conn, product_code.upper())
    if result["product_name"] is None:
        raise HTTPException(404, "Такого товару немає в довіднику")
    return result


@router.get("/api/analytics/price-changes")
def price_changes(scope: ScopeDep, group: str | None = None, location: str | None = None) -> list[dict]:
    with connect(scope) as conn:
        return queries.price_changes(
            conn, group.upper() if group else None, location=location.upper() if location else None
        )


@router.get("/api/analytics/spend")
def spend(
    scope: ScopeDep,
    by: Literal["location", "category", "supplier", "group"] = "location",
    location: str | None = None,
) -> list[dict]:
    with connect(scope) as conn:
        return queries.spend(conn, by, location.upper() if location else None)


@router.get("/api/analytics/new-items")
def new_items(scope: ScopeDep) -> list[dict]:
    with connect(scope) as conn:
        return queries.new_items(conn)


@router.get("/api/analytics/suppliers/compare")
def supplier_comparison(scope: ScopeDep) -> list[dict]:
    with connect(scope) as conn:
        return queries.supplier_comparison(conn)


@router.get("/api/documents/{document_id}")
def document(document_id: int, scope: ScopeDep) -> Response:
    with connect(scope) as conn:
        row = conn.execute(
            "SELECT content, mime_type, file_name FROM core.documents WHERE id = %s", (document_id,)
        ).fetchone()
    if row is None or row[0] is None:
        raise HTTPException(404, "Документ не знайдено")
    # Ім'я файлу потрапляє в заголовок: лишаємо лише безпечні символи
    name = re.sub(r"[^\w.\- ]", "_", row[2].rsplit("/", 1)[-1])
    return Response(
        content=bytes(row[0]),
        media_type=row[1] or "application/octet-stream",
        headers={"Content-Disposition": f'inline; filename="{name}"'},
    )
