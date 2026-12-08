"""Модели входных справочников (YAML) и сгенерированных документов."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

# ---------- Входные данные ----------


class Location(BaseModel):
    code: str
    name: str
    address: str


class Period(BaseModel):
    start: date
    end: date


class Company(BaseModel):
    code: str
    name: str
    short_name: str
    language: str
    city: str
    currency: str
    currency_symbol: str
    vat_rate: Decimal
    edrpou: str
    iban: str
    director: str
    period: Period
    seed: int
    locations: list[Location]


class Group(BaseModel):
    code: str
    name: str


class Category(BaseModel):
    code: str
    name: str
    groups: list[Group]


class Product(BaseModel):
    code: str
    name: str
    group: str
    unit: str
    synonyms: list[str] = Field(default_factory=list)


class Catalog(BaseModel):
    categories: list[Category]
    products: list[Product]


class Discount(BaseModel):
    percent: Decimal
    min_units: int
    group: str


class Terms(BaseModel):
    prices_include_vat: bool
    price_change: Literal["fixed", "notice"]
    notice_days: int | None = None
    payment_days: int
    delivery_free_from: Decimal | None
    delivery_fee: Decimal | None
    min_order: Decimal | None
    claim_quantity_days: int
    claim_quality_days: int
    discount: Discount | None
    late_penalty_percent: Decimal | None
    force_majeure: Literal["a", "b"]


class Schedule(BaseModel):
    weekdays: list[int]  # 0 = понедельник
    every_weeks: int = 1
    week_offset: int = 0


class ContractInfo(BaseModel):
    number: str
    date_v1: date
    date_v2: date
    effective_v1: date = date(2026, 1, 1)
    effective_v2: date = date(2026, 4, 1)


class SpecItem(BaseModel):
    product: str
    name: str
    price_v1: Decimal | None
    price_v2: Decimal | None
    qty: tuple[int, int]
    p: float


class PriceNotice(BaseModel):
    date: date
    effective: date
    product: str
    new_price: Decimal
    reason: str | None = None


class Supplier(BaseModel):
    code: str
    name: str
    doc_prefix: str
    vat_payer: bool
    director: str
    edrpou: str
    iban: str
    address: str
    schedule: Schedule
    contract: ContractInfo
    terms_v1: Terms
    terms_v2: dict  # только отличия от v1; полные условия даёт terms(version)
    spec: list[SpecItem]
    price_notices: list[PriceNotice] = Field(default_factory=list)

    def terms(self, version: int) -> Terms:
        if version == 1:
            return self.terms_v1
        return Terms.model_validate(self.terms_v1.model_dump() | self.terms_v2)


class Scenario(BaseModel):
    id: str
    kind: Literal[
        "price_above_contract",
        "double_vat",
        "vat_non_payer",
        "price_early",
        "discount_missing",
        "arithmetic_error",
        "non_contract_item",
        "delivery_fee_wrong",
        "duplicate",
        "short_delivery",
        "wrong_item",
        "not_ordered",
    ]
    title: str
    supplier: str
    locations: list[str]
    from_: date = Field(alias="from")
    to: date
    product: str | None = None
    actual_product: str | None = None
    name: str | None = None
    price: Decimal | None = None
    qty: Decimal | None = None
    delta: Decimal | None = None
    invoiced_qty: Decimal | None = None
    actual_qty: Decimal | None = None


class Dataset(BaseModel):
    company: Company
    catalog: Catalog
    suppliers: list[Supplier]
    scenarios: list[Scenario]

    def supplier(self, code: str) -> Supplier:
        return next(s for s in self.suppliers if s.code == code)

    def product(self, code: str) -> Product:
        return next(p for p in self.catalog.products if p.code == code)

    def location(self, code: str) -> Location:
        return next(loc for loc in self.company.locations if loc.code == code)


# ---------- Сгенерированные документы ----------


class InvoiceLine(BaseModel):
    product: str | None  # код из справочника; None для строки доставки
    name: str  # как написано в накладной
    unit: str
    qty: Decimal
    price: Decimal  # без ПДВ
    amount: Decimal  # как напечатано (может содержать заложенную ошибку)
    kind: Literal["goods", "discount", "delivery"] = "goods"


class Invoice(BaseModel):
    number: str
    date: date
    supplier: str
    location: str
    contract_version: int
    lines: list[InvoiceLine]
    subtotal: Decimal  # без ПДВ
    vat: Decimal
    total: Decimal
    vat_shown: bool  # печатается ли ПДВ в накладной
    file: str = ""
    duplicate_of: str | None = None  # для дублей: файл оригинала


class ActLine(BaseModel):
    name: str
    unit: str
    invoiced_qty: Decimal
    actual_qty: Decimal
    note: str


class Act(BaseModel):
    number: str
    date: date
    invoice_number: str
    supplier: str
    location: str
    lines: list[ActLine]
    file: str = ""


class Discrepancy(BaseModel):
    id: str
    kind: str
    title: str
    supplier: str
    location: str
    invoice_number: str
    invoice_file: str
    invoice_date: date
    line: int | None  # номер строки в накладной (с 1), если относится к строке
    act_number: str | None = None
    expected: str  # как должно быть
    actual: str  # как в документе
    overpayment: Decimal  # переплата с ПДВ, грн


class ContractChange(BaseModel):
    supplier: str
    change: Literal["added", "removed", "changed", "renumbered"]
    assessment: Literal["good", "bad", "neutral"]
    topic: str
    clause_v1: str | None
    clause_v2: str | None
    quote_v1: str | None
    quote_v2: str | None
