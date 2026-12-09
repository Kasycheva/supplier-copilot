"""API договорів.

GET  /api/contracts/{supplier}/compare  — порівняння двох останніх редакцій (готовий результат із бази)
GET  /api/contracts/search?q=...         — пошук за змістом у пунктах договорів
POST /api/contracts                      — завантажити нову редакцію (PDF): зберегти й одразу порівняти
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile

from supplier_copilot.config import Settings, get_settings
from supplier_copilot.contracts.compare import compare
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.contracts.repository import save_contract
from supplier_copilot.contracts.search import ClauseHit, search_clauses
from supplier_copilot.invoices import repository as inv_repo
from supplier_copilot.invoices.extract_pdf import NotRecognized

router = APIRouter(prefix="/api/contracts", tags=["contracts"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _connect(settings: Settings) -> psycopg.Connection:
    if settings.database_url_app is None:
        raise HTTPException(503, "База не налаштована")
    return psycopg.connect(settings.database_url_app.get_secret_value(), autocommit=True)


@router.get("/search")
def search(
    settings: SettingsDep,
    q: Annotated[str, Query(min_length=3, max_length=300)],
    supplier: str | None = None,
    on: date | None = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> list[ClauseHit]:
    with _connect(settings) as conn:
        return search_clauses(conn, q, settings, supplier_code=supplier, on_date=on, limit=limit)


@router.get("/{supplier}/compare")
def compare_versions(supplier: str, settings: SettingsDep) -> dict:
    with _connect(settings) as conn:
        try:
            return compare(conn, settings, supplier.upper())
        except ValueError as e:
            raise HTTPException(404, str(e)) from e


@router.post("")
def upload_version(file: UploadFile, settings: SettingsDep) -> dict:
    if not settings.allow_uploads:
        raise HTTPException(403, "Завантаження документів на цьому сервері вимкнено")
    if file.content_type != "application/pdf":
        raise HTTPException(415, "Договір приймається у PDF")
    content = file.file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Файл більший за {settings.max_upload_mb} МБ")
    try:
        doc = extract_contract(content)
    except NotRecognized as e:
        raise HTTPException(422, f"Не вдалося розпізнати договір: {e}") from e
    with _connect(settings) as conn:
        catalog = inv_repo.load_catalog(conn)
        supplier = catalog.supplier_by_name(doc.supplier_name)
        if supplier is None:
            raise HTTPException(422, f"Постачальника «{doc.supplier_name}» немає в довіднику")
        doc_id, _ = inv_repo.store_document(
            conn, content, file.filename or "contract.pdf", file.content_type, "contract"
        )
        save_contract(conn, doc, catalog, doc_id, settings)
        try:
            return compare(conn, settings, supplier, refresh=True)
        except ValueError:
            return {"supplier_code": supplier, "changes": [], "message": "Це перша редакція — порівнювати немає з чим"}
