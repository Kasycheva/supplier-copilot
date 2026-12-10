"""API договорів.

GET  /api/contracts/{supplier}/compare  — порівняння двох останніх редакцій (готовий результат із бази)
GET  /api/contracts/search?q=...         — пошук за змістом у пунктах договорів
POST /api/contracts                      — завантажити нову редакцію (PDF): зберегти й одразу порівняти
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile

from supplier_copilot.api.deps import ScopeDep, connect, enforce_limit
from supplier_copilot.contracts.compare import compare
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.contracts.repository import save_contract
from supplier_copilot.contracts.search import ClauseHit, search_clauses
from supplier_copilot.invoices import repository as inv_repo
from supplier_copilot.lang import NotRecognized

router = APIRouter(prefix="/api/contracts", tags=["contracts"])


@router.get("/search")
def search(
    request: Request,
    scope: ScopeDep,
    q: Annotated[str, Query(min_length=3, max_length=300)],
    supplier: str | None = None,
    on: date | None = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> list[ClauseHit]:
    enforce_limit(request, scope.settings)  # пошук викликає модель ембедингів: рахуємо в ліміт відвідувача
    with connect(scope, autocommit=True) as conn:
        return search_clauses(conn, q, scope.settings, supplier_code=supplier, on_date=on, limit=limit)


@router.get("/{supplier}/compare")
def compare_versions(request: Request, supplier: str, scope: ScopeDep) -> dict:
    # Публічна версія віддає лише готові порівняння; нове порівняння потребує моделі й іде під ліміт
    public = scope.settings.environment == "demo"
    with connect(scope, autocommit=True) as conn:
        try:
            return compare(
                conn,
                scope,
                supplier.upper(),
                compute=not public,
                on_compute=lambda: enforce_limit(request, scope.settings),
            )
        except LookupError as e:
            raise HTTPException(404, "Порівняння для цього постачальника ще не підготовлено") from e
        except ValueError as e:
            raise HTTPException(404, str(e)) from e


@router.post("")
def upload_version(file: UploadFile, scope: ScopeDep) -> dict:
    settings = scope.settings
    if not settings.allow_uploads:
        raise HTTPException(403, "Завантаження документів на цьому сервері вимкнено")
    if file.content_type != "application/pdf":
        raise HTTPException(415, "Договір приймається у PDF")
    content = file.file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Файл більший за {settings.max_upload_mb} МБ")
    try:
        doc = extract_contract(content, scope.lang)
    except NotRecognized as e:
        raise HTTPException(422, f"Не вдалося розпізнати договір: {e}") from e
    with connect(scope, autocommit=True) as conn:
        catalog = inv_repo.load_catalog(conn)
        supplier = catalog.supplier_by_name(doc.supplier_name)
        if supplier is None:
            raise HTTPException(422, f"Постачальника «{doc.supplier_name}» немає в довіднику")
        doc_id, _ = inv_repo.store_document(
            conn, content, file.filename or "contract.pdf", file.content_type, "contract"
        )
        save_contract(conn, doc, catalog, doc_id, settings, scope.lang)
        try:
            return compare(conn, scope, supplier, refresh=True)
        except ValueError:
            return {"supplier_code": supplier, "changes": [], "message": "Це перша редакція — порівнювати немає з чим"}
