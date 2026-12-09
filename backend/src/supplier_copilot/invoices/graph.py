"""Граф загрузки накладной (LangGraph).

    START → extract → normalize → validate → review (⏸ пауза: человек) → save → END

Состояние графа хранится в Postgres (схема graph), поэтому пауза переживает перезапуск сервера:
человек может подтвердить накладную хоть на следующий день — граф продолжит с того же места.

В состоянии только JSON-совместимые значения (числа — строками), чтобы его можно было сохранить.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

from supplier_copilot.config import Settings
from supplier_copilot.datagen.money import money
from supplier_copilot.invoices import repository as repo
from supplier_copilot.invoices.extract_llm import extract_llm
from supplier_copilot.invoices.extract_pdf import NotRecognized, extract_pdf
from supplier_copilot.invoices.normalize import Catalog, match_line, pick_with_llm
from supplier_copilot.invoices.schemas import ExtractedInvoice, Issue, LineMatch, ReviewDecision
from supplier_copilot.invoices.validate import check_invoice


class IngestState(TypedDict, total=False):
    document_id: int
    auto_confirm: bool  # загрузка готового набора: без паузы
    extracted: dict  # ExtractedInvoice
    extract_method: str  # pdf | llm
    supplier_code: str | None
    location_code: str | None
    matches: list[dict]  # LineMatch
    issues: list[dict]  # Issue
    decision: dict  # ReviewDecision
    invoice_id: int | None
    status: str  # confirmed | rejected | failed


@dataclass
class Deps:
    """Что нужно шагам графа: подключение к базе (роль sc_app), справочник, настройки."""

    conn: psycopg.Connection
    catalog: Catalog
    settings: Settings
    vat_rate: Decimal  # из профиля компании (company.yaml), а не из кода


def _dump(model: BaseModel) -> dict:
    return model.model_dump(mode="json")


def _round_money(inv: ExtractedInvoice) -> ExtractedInvoice:
    """Модель может вернуть 16488.0 — приводим суммы к копейкам, как в документе."""
    for ln in inv.lines:
        ln.price, ln.amount = money(ln.price), money(ln.amount)
    inv.subtotal, inv.vat, inv.total = money(inv.subtotal), money(inv.vat), money(inv.total)
    return inv


def build_graph(deps: Deps, checkpointer=None):
    def extract(state: IngestState) -> dict:
        content, mime, _name = repo.load_document(deps.conn, state["document_id"])
        if mime == "application/pdf":
            try:
                return {"extracted": _dump(extract_pdf(content)), "extract_method": "pdf"}
            except NotRecognized:
                pass  # незнакомый макет или скан в PDF — передаём модели
        invoice = _round_money(extract_llm(content, mime, deps.settings))
        return {"extracted": _dump(invoice), "extract_method": "llm"}

    def normalize(state: IngestState) -> dict:
        invoice = ExtractedInvoice.model_validate(state["extracted"])
        supplier = deps.catalog.supplier_by_name(invoice.supplier_name)
        location = deps.catalog.location_by_text(invoice.delivery_to)
        matches = [match_line(ln, supplier, deps.catalog) for ln in invoice.lines]
        # Модель — только для непонятных строк и только при ручной загрузке (массовая — без расходов)
        if not state.get("auto_confirm") and deps.settings.google_api_key is not None:
            for m in matches:
                if m.product_code is None and m.candidates:
                    line = next(ln for ln in invoice.lines if ln.line_no == m.line_no)
                    code = pick_with_llm(line.written_name, m.candidates, deps.catalog, deps.settings)
                    if code:
                        m.product_code, m.method = code, "llm"
        return {"supplier_code": supplier, "location_code": location, "matches": [_dump(m) for m in matches]}

    def validate(state: IngestState) -> dict:
        invoice = ExtractedInvoice.model_validate(state["extracted"])
        issues: list[Issue] = []
        supplier = state.get("supplier_code")
        if supplier is None:
            issues.append(
                Issue(code="unknown_supplier", message=f"Постачальника «{invoice.supplier_name}» немає в довіднику")
            )
        if state.get("location_code") is None:
            issues.append(
                Issue(code="unknown_location", message=f"Не вдалося визначити об'єкт: «{invoice.delivery_to}»")
            )
        for m in (LineMatch.model_validate(x) for x in state["matches"]):
            line = next(ln for ln in invoice.lines if ln.line_no == m.line_no)
            if line.kind == "goods" and m.product_code is None:
                issues.append(
                    Issue(
                        code="unknown_product",
                        line_no=m.line_no,
                        severity="warning",
                        message=f"Рядок {m.line_no}: товар «{line.written_name}» не знайдено в довіднику",
                    )
                )
        if supplier:
            s = deps.catalog.suppliers[supplier]
            for same in repo.find_same_number(deps.conn, s["id"], invoice.number):
                issues.append(
                    Issue(
                        code="duplicate_number",
                        message=(
                            f"Накладна {invoice.number} цього постачальника вже є в базі "
                            f"(від {same['invoice_date']}, сума {same['total']})"
                        ),
                    )
                )
            # Арифметика и ПДВ (invoices/validate.py)
            issues += check_invoice(invoice, vat_payer=s["vat_payer"], vat_rate=deps.vat_rate)
        return {"issues": [_dump(i) for i in issues]}

    def review(state: IngestState) -> dict:
        if state.get("auto_confirm"):
            return {"decision": _dump(ReviewDecision(action="confirm"))}
        # ⏸ Пауза: показываем человеку всё, что нужно для решения. Ответ придёт через Command(resume=...)
        answer = interrupt(
            {
                "extracted": state["extracted"],
                "extract_method": state["extract_method"],
                "supplier_code": state.get("supplier_code"),
                "location_code": state.get("location_code"),
                "matches": state["matches"],
                "issues": state["issues"],
            }
        )
        return {"decision": _dump(ReviewDecision.model_validate(answer))}

    def save(state: IngestState) -> dict:
        decision = ReviewDecision.model_validate(state["decision"])
        supplier, location = state.get("supplier_code"), state.get("location_code")
        if decision.action == "reject" or supplier is None or location is None:
            return {"status": "rejected", "invoice_id": None}
        matches = [LineMatch.model_validate(m) for m in state["matches"]]
        for m in matches:  # исправления человека важнее автоматического сопоставления
            if m.line_no in decision.products:
                m.product_code, m.method = decision.products[m.line_no], "human"
        invoice_id = repo.save_invoice(
            deps.conn,
            ExtractedInvoice.model_validate(state["extracted"]),
            matches,
            deps.catalog,
            supplier,
            location,
            state["document_id"],
            "confirmed",
        )
        return {"status": "confirmed", "invoice_id": invoice_id}

    builder = StateGraph(IngestState)
    for name, fn in [
        ("extract", extract),
        ("normalize", normalize),
        ("validate", validate),
        ("review", review),
        ("save", save),
    ]:
        builder.add_node(name, fn)
    builder.add_edge(START, "extract")
    builder.add_edge("extract", "normalize")
    builder.add_edge("normalize", "validate")
    builder.add_edge("validate", "review")
    builder.add_edge("review", "save")
    builder.add_edge("save", END)
    return builder.compile(checkpointer=checkpointer)


def review_payload(result: Any) -> dict | None:
    """Что показать человеку, если граф остановился на паузе."""
    interrupts = getattr(result, "interrupts", None)
    return interrupts[0].value if interrupts else None
