"""API завантаження накладної з паузою на підтвердження людиною.

    POST /api/invoices                     — завантажити файл; граф зупиняється на паузі й повертає,
                                             що розпізнав і які проблеми знайшов
    GET  /api/invoices/review/{thread_id}  — знову отримати паузу (наприклад, після перезавантаження сторінки)
    POST /api/invoices/review/{thread_id}  — рішення людини: confirm / reject (+ виправлення товарів)

Пауза зберігається в Postgres (схема graph), тому між запитами сервер може перезапуститися.
"""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from pydantic import BaseModel

from supplier_copilot import limits
from supplier_copilot.api.agent import _client_ip
from supplier_copilot.company import vat_rate
from supplier_copilot.config import Settings, get_settings
from supplier_copilot.db.admin import DATA_ROOT
from supplier_copilot.invoices import browse
from supplier_copilot.invoices import repository as repo
from supplier_copilot.invoices.graph import Deps, build_graph, review_payload
from supplier_copilot.invoices.schemas import ReviewDecision

router = APIRouter(prefix="/api/invoices", tags=["invoices"])
ALLOWED = {"application/pdf", "image/jpeg", "image/png"}


@contextmanager
def _graph(settings: Settings):
    """Граф зі збереженням пауз у Postgres. Два підключення: для LangGraph (свої вимоги) і для даних."""
    if settings.database_url_app is None:
        raise HTTPException(503, "База не налаштована")
    url = settings.database_url_app.get_secret_value()
    with PostgresSaver.from_conn_string(url) as checkpointer, psycopg.connect(url, autocommit=True) as conn:
        deps = Deps(conn=conn, catalog=repo.load_catalog(conn), settings=settings, vat_rate=vat_rate(settings.dataset))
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
    # Звичайна (не async) функція: усередині довгі операції з базою та моделлю,
    # FastAPI виконає її в окремому потоці й не заблокує інші запити
    # Перевірка на сервері, а не лише прихована кнопка в інтерфейсі
    if not settings.allow_uploads:
        raise HTTPException(403, "Завантаження документів на цьому сервері вимкнено")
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
        raise HTTPException(403, "Завантаження документів на цьому сервері вимкнено")
    with _graph(settings) as (graph, _conn):
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        if not snapshot.values or not snapshot.next:
            raise HTTPException(409, "Ця накладна вже не чекає на рішення")
        result = graph.invoke(Command(resume=decision.model_dump(mode="json")), config, version="v2")
        return _answer(thread_id, result)


# ---------- перегляд ----------


def _read_conn(settings: Settings) -> psycopg.Connection:
    if settings.database_url_app is None:
        raise HTTPException(503, "База не налаштована")
    return psycopg.connect(settings.database_url_app.get_secret_value())


@router.get("")
def list_invoices(
    settings: SettingsDep,
    supplier: str | None = None,
    location: str | None = None,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")] = None,
    only_issues: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    with _read_conn(settings) as conn:
        return browse.list_invoices(
            conn, supplier=supplier, location=location, month=month, only_issues=only_issues, limit=limit, offset=offset
        )


@router.get("/samples")
def samples(settings: SettingsDep) -> list[dict]:
    """Готові приклади для прогону без запису в базу."""
    return [{"key": k, **{f: v for f, v in s.items() if f != "path"}} for k, s in _samples(settings).items()]


class DemoRun(BaseModel):
    sample: str


@router.post("/demo-run")
def demo_run(body: DemoRun, request: Request, settings: SettingsDep) -> dict:
    """Прогін готового прикладу через граф до паузи. Рішення не буде — у базу нічого не пишеться."""
    sample = _samples(settings).get(body.sample)
    if sample is None:
        raise HTTPException(404, "Такого прикладу немає")
    if sample["kind"] == "photo":  # фото розпізнає модель — рахуємо в ліміт запитань
        allowed, _ = limits.take(limits.client_key(_client_ip(request), settings), settings)
        if not allowed:
            raise HTTPException(429, "Ліміт запитів на годину вичерпано. Спробуйте пізніше.")
    if settings.database_url_app is None:
        raise HTTPException(503, "База не налаштована")
    with psycopg.connect(settings.database_url_app.get_secret_value(), autocommit=True) as conn:
        deps = Deps(conn=conn, catalog=repo.load_catalog(conn), settings=settings, vat_rate=vat_rate(settings.dataset))
        graph = build_graph(deps, checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": f"demo-{uuid.uuid4()}"}}
        try:
            result = graph.invoke({"demo_path": str(sample["path"]), "auto_confirm": False}, config, version="v2")
        except Exception as e:
            if "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e):
                raise HTTPException(503, "Модель тимчасово недоступна (ліміт безкоштовного тарифу).") from e
            raise
    return {"status": "review", "demo": True, "review": review_payload(result)}


def _samples(settings: Settings) -> dict[str, dict]:
    """Приклади з готового набору: де помилку видно вже під час завантаження, і одне фото."""
    out = DATA_ROOT / settings.dataset / "generated"
    expected = json.loads((out / "expected" / "discrepancies.json").read_text(encoding="utf-8"))
    by_kind = {d["kind"]: d for d in expected}
    result: dict[str, dict] = {}
    for key, kind in (
        ("arithmetic", "arithmetic_error"),
        ("vat_non_payer", "vat_non_payer"),
        ("non_contract", "non_contract_item"),
    ):
        if kind in by_kind:
            d = by_kind[kind]
            result[key] = {
                "kind": "pdf",
                "path": out / d["invoice_file"],
                "invoice_number": d["invoice_number"],
                "supplier": d["supplier"],
            }
    photos = json.loads((out / "expected" / "photos.json").read_text(encoding="utf-8"))
    if photos:
        result["photo"] = {
            "kind": "photo",
            "path": out / photos[0]["photo"],
            "invoice_number": photos[0]["invoice_number"],
            "supplier": None,
        }
    return result


@router.get("/{invoice_id}")
def invoice(invoice_id: int, settings: SettingsDep) -> dict:
    with _read_conn(settings) as conn:
        result = browse.invoice_detail(conn, invoice_id)
    if result is None:
        raise HTTPException(404, "Накладну не знайдено")
    return result
