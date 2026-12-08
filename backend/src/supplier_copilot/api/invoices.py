"""API загрузки накладной с паузой на подтверждение человеком.

    POST /api/invoices                     — загрузить файл; граф останавливается на паузе и возвращает,
                                             что распознал и какие проблемы нашёл
    GET  /api/invoices/review/{thread_id}  — снова получить паузу (например, после перезагрузки страницы)
    POST /api/invoices/review/{thread_id}  — решение человека: confirm / reject (+ исправления товаров)

Пауза хранится в Postgres (схема graph), поэтому между запросами сервер может перезапуститься.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from functools import lru_cache
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from supplier_copilot.config import Settings, get_settings
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.db.admin import DATA_ROOT
from supplier_copilot.invoices import repository as repo
from supplier_copilot.invoices.graph import Deps, build_graph, review_payload
from supplier_copilot.invoices.schemas import ReviewDecision

router = APIRouter(prefix="/api/invoices", tags=["invoices"])
ALLOWED = {"application/pdf", "image/jpeg", "image/png"}


@lru_cache
def _vat_rate(dataset: str):
    return load_dataset(DATA_ROOT / dataset).company.vat_rate


@contextmanager
def _graph(settings: Settings):
    """Граф с сохранением пауз в Postgres. Два подключения: для LangGraph (свои требования) и для данных."""
    if settings.database_url_app is None:
        raise HTTPException(503, "База не настроена")
    url = settings.database_url_app.get_secret_value()
    with PostgresSaver.from_conn_string(url) as checkpointer, psycopg.connect(url, autocommit=True) as conn:
        deps = Deps(conn=conn, catalog=repo.load_catalog(conn), settings=settings, vat_rate=_vat_rate(settings.dataset))
        yield build_graph(deps, checkpointer=checkpointer), conn


def _answer(thread_id: str, result) -> dict:
    payload = review_payload(result)
    if payload is not None:
        return {"thread_id": thread_id, "status": "review", "review": payload}
    state = result.value
    return {"thread_id": thread_id, "status": state["status"], "invoice_id": state.get("invoice_id")}


SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.post("")
def upload_invoice(file: UploadFile, settings: SettingsDep) -> dict:
    # Обычная (не async) функция: внутри долгие операции с базой и моделью,
    # FastAPI выполнит её в отдельном потоке и не заблокирует остальные запросы
    # Проверка на сервере, а не только скрытая кнопка в интерфейсе
    if not settings.allow_uploads:
        raise HTTPException(403, "Завантаження документів вимкнено в демо")
    if file.content_type not in ALLOWED:
        raise HTTPException(415, "Підтримуються лише PDF, JPEG і PNG")
    content = file.file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Файл більший за {settings.max_upload_mb} МБ")

    with _graph(settings) as (graph, conn):
        doc_id, existed = repo.store_document(conn, content, file.filename or "upload", file.content_type, "invoice")
        if existed:
            row = conn.execute("SELECT id FROM core.invoices WHERE document_id = %s", (doc_id,)).fetchone()
            if row:
                raise HTTPException(409, f"Цей файл уже завантажено (накладна #{row[0]})")
        thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": thread_id}}
        result = graph.invoke({"document_id": doc_id, "auto_confirm": False}, config, version="v2")
        return _answer(thread_id, result)


@router.get("/review/{thread_id}")
def get_review(thread_id: str, settings: SettingsDep) -> dict:
    with _graph(settings) as (graph, _conn):
        snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
        if not snapshot.values:
            raise HTTPException(404, "Такого завантаження немає")
        pending = [i.value for task in snapshot.tasks for i in task.interrupts]
        if pending:
            return {"thread_id": thread_id, "status": "review", "review": pending[0]}
        return {
            "thread_id": thread_id,
            "status": snapshot.values.get("status"),
            "invoice_id": snapshot.values.get("invoice_id"),
        }


@router.post("/review/{thread_id}")
def decide(thread_id: str, decision: ReviewDecision, settings: SettingsDep) -> dict:
    if not settings.allow_uploads:
        raise HTTPException(403, "Завантаження документів вимкнено в демо")
    with _graph(settings) as (graph, _conn):
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        if not snapshot.values or not snapshot.next:
            raise HTTPException(409, "Ця накладна вже не чекає на рішення")
        result = graph.invoke(Command(resume=decision.model_dump(mode="json")), config, version="v2")
        return _answer(thread_id, result)
