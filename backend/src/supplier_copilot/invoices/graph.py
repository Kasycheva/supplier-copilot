"""Граф завантаження накладної (LangGraph).

    START → extract → normalize → validate → review (⏸ пауза: людина) → save → END

Стан графа зберігається в Postgres (схема graph), тому пауза переживає перезапуск сервера:
людина може підтвердити накладну хоч наступного дня — граф продовжить із того самого місця.

У стані лише JSON-сумісні значення (числа — рядками), щоб його можна було зберегти.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel

from supplier_copilot.config import Settings
from supplier_copilot.datagen.models import Company
from supplier_copilot.datagen.money import money
from supplier_copilot.invoices import repository as repo
from supplier_copilot.invoices.extract_llm import extract_llm
from supplier_copilot.invoices.extract_pdf import NotRecognized, extract_pdf
from supplier_copilot.invoices.normalize import Catalog, match_line, pick_with_llm
from supplier_copilot.invoices.schemas import ExtractedInvoice, Issue, LineMatch, ReviewDecision
from supplier_copilot.invoices.validate import check_invoice
from supplier_copilot.lang import Lang


class IngestState(TypedDict, total=False):
    document_id: int
    demo_path: str  # прогін прикладу: файл із диска; дубль не перевіряється, у базу не пишеться
    auto_confirm: bool  # завантаження готового набору: без паузи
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
    """Що потрібно крокам графа: підключення до бази (роль sc_app), довідник, налаштування, клієнт."""

    conn: psycopg.Connection
    catalog: Catalog
    settings: Settings
    company: Company  # профіль компанії (company.yaml): основна ставка ПДВ
    lang: Lang  # мовний пакет документів клієнта


def _dump(model: BaseModel) -> dict:
    return model.model_dump(mode="json")


def _round_money(inv: ExtractedInvoice) -> ExtractedInvoice:
    """Модель може повернути 16488.0 — приводимо суми до копійок, як у документі."""
    for ln in inv.lines:
        ln.price, ln.amount = money(ln.price), money(ln.amount)
    inv.subtotal, inv.vat, inv.total = money(inv.subtotal), money(inv.vat), money(inv.total)
    return inv


def build_graph(deps: Deps, checkpointer=None):
    def extract(state: IngestState) -> dict:
        if state.get("demo_path"):
            path = Path(state["demo_path"])
            content, mime = path.read_bytes(), "application/pdf" if path.suffix == ".pdf" else "image/jpeg"
        else:
            content, mime, _name = repo.load_document(deps.conn, state["document_id"])
        if mime == "application/pdf":
            try:
                return {"extracted": _dump(extract_pdf(content, deps.lang)), "extract_method": "pdf"}
            except NotRecognized:
                pass  # незнайомий макет або скан у PDF — передаємо моделі
        invoice = _round_money(extract_llm(content, mime, deps.settings))
        return {"extracted": _dump(invoice), "extract_method": "llm"}

    def normalize(state: IngestState) -> dict:
        invoice = ExtractedInvoice.model_validate(state["extracted"])
        supplier = deps.catalog.supplier_by_name(invoice.supplier_name)
        location = deps.catalog.location_by_text(invoice.delivery_to)
        matches = [match_line(ln, supplier, deps.catalog) for ln in invoice.lines]
        # Модель — лише для незрозумілих рядків і лише під час ручного завантаження (масове — без витрат)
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
        L = deps.lang
        issues: list[Issue] = []
        supplier = state.get("supplier_code")
        if supplier is None:
            issues.append(
                Issue(code="unknown_supplier", message=L.t("checks.unknown_supplier", name=invoice.supplier_name))
            )
        if state.get("location_code") is None:
            issues.append(
                Issue(code="unknown_location", message=L.t("checks.unknown_location", text=invoice.delivery_to))
            )
        product_rates = {}
        for m in (LineMatch.model_validate(x) for x in state["matches"]):
            line = next(ln for ln in invoice.lines if ln.line_no == m.line_no)
            if m.product_code is not None:
                p = deps.catalog.products[m.product_code]
                if p["vat_rate"] is not None:
                    product_rates[m.line_no] = (p["name"], p["vat_rate"])
            if line.kind == "goods" and m.product_code is None:
                issues.append(
                    Issue(
                        code="unknown_product",
                        line_no=m.line_no,
                        severity="warning",
                        message=L.t("checks.unknown_product", n=m.line_no, name=line.written_name),
                    )
                )
        if supplier:
            s = deps.catalog.suppliers[supplier]
            same_number = [] if state.get("demo_path") else repo.find_same_number(deps.conn, s["id"], invoice.number)
            for same in same_number:
                issues.append(
                    Issue(
                        code="duplicate_number",
                        message=L.t(
                            "checks.duplicate_number",
                            number=invoice.number,
                            date=L.short_date(same["invoice_date"]),
                            total=L.money(same["total"]),
                        ),
                    )
                )
            # Арифметика й ПДВ (invoices/validate.py)
            issues += check_invoice(invoice, s["vat_payer"], deps.company.vat_rate, L, product_rates)
        return {"issues": [_dump(i) for i in issues]}

    def review(state: IngestState) -> dict:
        if state.get("auto_confirm"):
            return {"decision": _dump(ReviewDecision(action="confirm"))}
        # ⏸ Пауза: показуємо людині все, що потрібно для рішення. Відповідь прийде через Command(resume=...)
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
        for m in matches:  # виправлення людини важливіші за автоматичне зіставлення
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
            deps.company.vat_rate,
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
    """Що показати людині, якщо граф зупинився на паузі."""
    interrupts = getattr(result, "interrupts", None)
    return interrupts[0].value if interrupts else None
