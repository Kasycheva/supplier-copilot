"""Распознавание текстовой PDF-накладной кодом (pdfplumber), без модели: быстро, бесплатно, точно.

Работает для знакомого макета «видаткова накладна». Если документ не похож
(нет текстового слоя, скан, другой макет) — бросаем NotRecognized, и граф передаёт файл модели.
"""

from __future__ import annotations

import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation

import pdfplumber

from supplier_copilot.invoices.schemas import ExtractedInvoice, ExtractedLine

MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "січня",
            "лютого",
            "березня",
            "квітня",
            "травня",
            "червня",
            "липня",
            "серпня",
            "вересня",
            "жовтня",
            "листопада",
            "грудня",
        ],
        start=1,
    )
}


class NotRecognized(Exception):
    """Документ нельзя надёжно разобрать кодом — нужна модель."""


def parse_amount(text: str) -> Decimal:
    """'1 150,00 грн' → Decimal('1150.00'); '-325,20' → Decimal('-325.20')."""
    cleaned = re.sub(r"[^\d,.\-]", "", text.replace(" ", " ")).replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation as e:
        raise NotRecognized(f"не число: {text!r}") from e


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"^{label}:\s*(.+)$", text, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def _total(text: str, label: str) -> Decimal | None:
    m = re.search(rf"{label}\s*([-\d\s ]+,\d{{2}})", text)
    return parse_amount(m.group(1)) if m else None


def extract_pdf(content: bytes) -> ExtractedInvoice:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
        tables = [t for page in doc.pages for t in page.extract_tables()]

    if "НАКЛАДНА" not in text:
        raise NotRecognized("нет текстового слоя или это не накладная")

    number = re.search(r"НАКЛАДНА\s*№\s*(\S+)", text)
    day = re.search(r"від\s+(\d{1,2})\s+(\w+)\s+(\d{4})", text)
    if not number or not day or day.group(2) not in MONTHS:
        raise NotRecognized("не найдены номер или дата")
    invoice_date = date(int(day.group(3)), MONTHS[day.group(2)], int(day.group(1)))

    supplier_block = re.search(r"^Постачальник:\s*(.+)\n(.+)$", text, flags=re.MULTILINE)
    if not supplier_block:
        raise NotRecognized("не найден постачальник")
    vat_note = (
        "Не є платником ПДВ"
        if "Не є платником ПДВ" in supplier_block.group(2)
        else ("Платник ПДВ" if "Платник ПДВ" in supplier_block.group(2) else None)
    )

    table = next((t for t in tables if t and t[0] and (t[0][0] or "").strip() == "№"), None)
    if not table:
        raise NotRecognized("не найдена таблица товаров")
    lines = []
    for row in table[1:]:
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        if len(cells) < 6 or not cells[0].isdigit():
            continue
        no, name, unit, qty, price, amount = cells[:6]
        kind = "discount" if name.lower().startswith("знижка") else "delivery" if name == "Доставка" else "goods"
        amount_value = parse_amount(amount)
        lines.append(
            ExtractedLine(
                line_no=int(no),
                kind=kind,
                written_name=name,
                unit=unit,
                qty=parse_amount(qty) if qty else Decimal(1),
                price=parse_amount(price) if price else amount_value,
                amount=amount_value,
            )
        )
    if not lines:
        raise NotRecognized("таблица пустая")

    vat_shown = "ПДВ" in text and _total(text, r"ПДВ\s*\d+%:") is not None
    total = _total(text, r"Всього з ПДВ:") if vat_shown else _total(text, r"Всього \(без ПДВ\):")
    subtotal = _total(text, r"Разом без ПДВ:") if vat_shown else total
    if total is None or subtotal is None:
        raise NotRecognized("не найдены итоги")

    return ExtractedInvoice(
        number=number.group(1),
        invoice_date=invoice_date,
        supplier_name=supplier_block.group(1).strip(),
        supplier_vat_note=vat_note,
        delivery_to=_field(text, "Доставка") or "",
        contract_ref=_field(text, "Підстава"),
        lines=lines,
        subtotal=subtotal,
        vat=_total(text, r"ПДВ\s*\d+%:") if vat_shown else Decimal("0.00"),
        total=total,
        vat_shown=vat_shown,
    )
