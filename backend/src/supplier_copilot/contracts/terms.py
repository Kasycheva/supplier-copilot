"""Условия договора в виде чисел — для сверки накладных кодом.

Извлекаются из текста пунктов правилами (регулярными выражениями) для знакомого шаблона договора.
Каждое условие хранит номер пункта, из которого взято, — чтобы вывод сверки ссылался на договор.
Для незнакомого шаблона договора правила вернут пустые значения; тогда условия нужно извлекать
моделью со structured output (как накладные с фото) — это следующий шаг, если появится такой клиент.
"""

from __future__ import annotations

import re
from decimal import Decimal

from pydantic import BaseModel


class Discount(BaseModel):
    percent: Decimal
    min_units: int
    group_name: str  # «Борошно і крупи» — как написано в договоре
    clause_no: str


class ContractTerms(BaseModel):
    payment_days: int | None = None
    payment_clause: str | None = None
    delivery_always_free: bool = False
    delivery_free_from: Decimal | None = None  # без ПДВ
    delivery_fee: Decimal | None = None  # без ПДВ
    delivery_clause: str | None = None
    min_order: Decimal | None = None
    min_order_clause: str | None = None
    discount: Discount | None = None
    price_change_notice_days: int | None = None  # None — цены неизменны
    price_clause: str | None = None
    vat_clause: str | None = None  # пункт «Ціни у Специфікації зазначені з / без ПДВ»


def _amount(text: str) -> Decimal:
    return Decimal(text.replace(" ", "").replace(" ", "").replace(",", "."))


def extract_terms(clauses: list[dict]) -> ContractTerms:
    """clauses — [{"clause_no": "3.1", "body": "…"}]."""
    t = ContractTerms()
    for c in clauses:
        body, no = c["body"], c["clause_no"]
        if m := re.search(r"протягом (\d+) банківськ", body):
            t.payment_days, t.payment_clause = int(m.group(1)), no
        if "Доставка здійснюється за рахунок Постачальника" in body:
            t.delivery_always_free, t.delivery_clause = True, no
        if m := re.search(r"Доставка безкоштовна при сумі поставки від ([\d\s ]+,\d{2})", body):
            t.delivery_free_from, t.delivery_clause = _amount(m.group(1)), no
            if fee := re.search(r"вартість доставки становить ([\d\s ]+,\d{2})", body):
                t.delivery_fee = _amount(fee.group(1))
        if m := re.search(r"Мінімальна сума однієї поставки становить ([\d\s ]+,\d{2})", body):
            t.min_order, t.min_order_clause = _amount(m.group(1)), no
        if m := re.search(r"від (\d+) одиниць товару групи «(.+?)».*?знижку ([\d,]+)%", body):
            t.discount = Discount(
                percent=_amount(m.group(3)), min_units=int(m.group(1)), group_name=m.group(2), clause_no=no
            )
        if m := re.search(r"змінити ціни.*?не пізніше ніж за (\d+)", body):
            t.price_change_notice_days, t.price_clause = int(m.group(1)), no
        if "Ціни у Специфікації зазначені" in body or "не є платником ПДВ" in body:
            t.vat_clause = no
        if "Ціни є незмінними" in body:
            t.price_clause = no
    return t
