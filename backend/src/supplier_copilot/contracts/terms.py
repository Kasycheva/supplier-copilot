"""Умови договору у вигляді чисел — для звірки накладних кодом.

Витягуються з тексту пунктів правилами (регулярними виразами) для знайомого шаблону договору.
Вирази — у мовному пакеті (data/lang/<мова>.yaml, розділ parse.terms), а не в коді.
Кожна умова зберігає номер пункту, з якого взята, — щоб висновок звірки посилався на договір.
Для незнайомого шаблону договору правила повернуть порожні значення; тоді умови треба витягувати
моделлю зі structured output (як накладні з фото) — це наступний крок, якщо з'явиться такий клієнт.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel

from supplier_copilot.lang import Lang


class Discount(BaseModel):
    percent: Decimal
    min_units: int
    group_name: str  # «Борошно і крупи» — як написано в договорі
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
    price_change_notice_days: int | None = None  # None — ціни незмінні
    price_clause: str | None = None
    vat_clause: str | None = None  # пункт «Ціни у Специфікації зазначені з / без ПДВ»


def extract_terms(clauses: list[dict], L: Lang) -> ContractTerms:
    """clauses — [{"clause_no": "3.1", "body": "…"}]."""

    def rx(name: str):
        return L.rx(f"parse.terms.{name}")

    t = ContractTerms()
    for c in clauses:
        body, no = c["body"], c["clause_no"]
        if m := rx("payment_days").search(body):
            t.payment_days, t.payment_clause = int(m.group("n")), no
        if rx("delivery_always_free").search(body):
            t.delivery_always_free, t.delivery_clause = True, no
        if m := rx("delivery_free_from").search(body):
            t.delivery_free_from, t.delivery_clause = L.parse_amount(m.group("amount")), no
            if fee := rx("delivery_fee").search(body):
                t.delivery_fee = L.parse_amount(fee.group("amount"))
        if m := rx("min_order").search(body):
            t.min_order, t.min_order_clause = L.parse_amount(m.group("amount")), no
        if m := rx("discount").search(body):
            t.discount = Discount(
                percent=L.parse_amount(m.group("percent")),
                min_units=int(m.group("units")),
                group_name=m.group("group"),
                clause_no=no,
            )
        if m := rx("price_notice").search(body):
            t.price_change_notice_days, t.price_clause = int(m.group("n")), no
        if rx("vat_clause").search(body):
            t.vat_clause = no
        if rx("price_fixed").search(body):
            t.price_clause = no
    return t
