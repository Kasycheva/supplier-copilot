"""Розпізнавання текстової PDF-накладної кодом (pdfplumber), без моделі: швидко, безкоштовно, точно.

Працює для знайомого макета накладної. Підписи й вирази беруться з мовного пакета (data/lang/<мова>.yaml).
Якщо документ не схожий (немає текстового шару, скан, інший макет) — кидаємо NotRecognized,
і граф передає файл моделі.
"""

from __future__ import annotations

import io
import re
from decimal import Decimal

import pdfplumber

from supplier_copilot.invoices.schemas import ExtractedInvoice, ExtractedLine
from supplier_copilot.lang import Lang, NotRecognized

__all__ = ["NotRecognized", "extract_pdf"]


def _field(text: str, label: str) -> str | None:
    m = re.search(rf"^{re.escape(label)}:\s*(.+)$", text, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def _amounts_after(text: str, label: re.Pattern, L: Lang) -> list[Decimal]:
    """Усі суми після підпису: «Разом без ПДВ: 1 150,00 грн» або «Subtotal excl. VAT: €1,150.00»."""
    rx = re.compile(label.pattern + r"\s*[^\d\-\n]{0,3}?(?P<value>" + L.amount_rx + ")")
    return [L.parse_amount(m.group("value")) for m in rx.finditer(text)]


def _one(text: str, key: str, L: Lang) -> Decimal | None:
    found = _amounts_after(text, L.rx(f"parse.invoice.{key}"), L)
    return found[0] if found else None


def _cells(row: list) -> list[str]:
    return [(c or "").replace("\n", " ").strip() for c in row]


def extract_pdf(content: bytes, L: Lang) -> ExtractedInvoice:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
        tables = [t for page in doc.pages for t in page.extract_tables()]

    P = "parse.invoice"
    if L.t(f"{P}.marker") not in text:
        raise NotRecognized("немає текстового шару або це не накладна")

    number = L.rx(f"{P}.number").search(text)
    day = L.rx(f"{P}.date").search(text)
    invoice_date = L.date_from_match(day) if day else None
    if not number or not invoice_date:
        raise NotRecognized("не знайдено номер або дату")

    supplier_block = L.rx(f"{P}.supplier", re.MULTILINE).search(text)
    if not supplier_block:
        raise NotRecognized("не знайдено постачальника")
    details = supplier_block.group("details")
    not_payer, payer = L.t("doc.not_vat_payer"), L.t("doc.vat_payer")
    vat_note = not_payer if not_payer in details else (payer if payer in details else None)

    header = L.raw("invoice.columns")[0]
    table = next((t for t in tables if t and t[0] and (t[0][0] or "").strip() == header), None)
    if not table:
        raise NotRecognized("не знайдено таблиці товарів")
    # Колонка ставки ПДВ є, якщо ставки різні (наприклад, в Ірландії)
    by_line = L.t("invoice.rate_column") in _cells(table[0])
    discount_prefix = L.t(f"{P}.discount_prefix").lower()
    delivery_name = L.t("lines.delivery")
    lines = []
    for row in table[1:]:
        cells = _cells(row)
        if len(cells) < (7 if by_line else 6) or not cells[0].isdigit():
            continue
        rate = None
        if by_line:
            no, name, unit, qty, price, rate_text, amount = cells[:7]
            rate = L.parse_amount(rate_text) if rate_text else None
        else:
            no, name, unit, qty, price, amount = cells[:6]
        if name.lower().startswith(discount_prefix):
            kind = "discount"
        elif name == delivery_name:
            kind = "delivery"
        else:
            kind = "goods"
        amount_value = L.parse_amount(amount)
        lines.append(
            ExtractedLine(
                line_no=int(no),
                kind=kind,
                written_name=name,
                unit=unit,
                qty=L.parse_amount(qty) if qty else Decimal(1),
                price=L.parse_amount(price) if price else amount_value,
                amount=amount_value,
                vat_rate=rate,
            )
        )
    if not lines:
        raise NotRecognized("таблиця порожня")

    # За однієї ставки — один рядок ПДВ, за кількох — по рядку на кожну ставку
    vat_lines = _amounts_after(text, L.rx(f"{P}.vat"), L)
    vat_shown = bool(vat_lines)
    total = _one(text, "total_with_vat", L) if vat_shown else _one(text, "total_without_vat", L)
    subtotal = _one(text, "subtotal", L) if vat_shown else total
    if total is None or subtotal is None:
        raise NotRecognized("не знайдено підсумків")

    return ExtractedInvoice(
        number=number.group("number"),
        invoice_date=invoice_date,
        supplier_name=supplier_block.group("name").strip(),
        supplier_vat_note=vat_note,
        delivery_to=_field(text, L.t(f"{P}.delivery_to")) or "",
        contract_ref=_field(text, L.t(f"{P}.basis")),
        lines=lines,
        subtotal=subtotal,
        vat=sum(vat_lines, Decimal("0.00")) if vat_shown else Decimal("0.00"),
        total=total,
        vat_shown=vat_shown,
    )
