"""Форма данных накладной на каждом шаге графа.

Одна и та же модель описывает результат и кода (pdfplumber), и модели (Gemini):
модель обязана вернуть JSON ровно этой формы (structured output).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ExtractedLine(BaseModel):
    line_no: int = Field(description="Номер рядка в таблиці накладної, з 1")
    kind: Literal["goods", "discount", "delivery"] = Field(
        description="goods — товар; discount — рядок знижки (сума від'ємна); delivery — доставка"
    )
    written_name: str = Field(description="Найменування точно як написано в накладній")
    unit: str = Field(description="Одиниця виміру як написано (кг, шт, мішок...); для знижки — порожньо")
    qty: Decimal = Field(description="Кількість; для знижки 1")
    price: Decimal = Field(description="Ціна без ПДВ за одиницю; для знижки дорівнює сумі")
    amount: Decimal = Field(description="Сума рядка без ПДВ точно як надрукована (навіть якщо з помилкою)")


class ExtractedInvoice(BaseModel):
    number: str = Field(description="Номер накладної, наприклад ЗО-00034")
    invoice_date: date
    supplier_name: str = Field(description="Назва постачальника, як у документі")
    supplier_vat_note: str | None = Field(
        default=None, description="Як у документі вказано статус ПДВ постачальника, наприклад 'Платник ПДВ'"
    )
    delivery_to: str = Field(description="Текст поля 'Доставка' (об'єкт і адреса)")
    contract_ref: str | None = Field(default=None, description="Текст поля 'Підстава' (договір)")
    lines: list[ExtractedLine]
    subtotal: Decimal = Field(description="Разом без ПДВ; якщо ПДВ немає — загальна сума")
    vat: Decimal = Field(description="Сума ПДВ; 0, якщо ПДВ не вказано")
    total: Decimal = Field(description="Всього до сплати")
    vat_shown: bool = Field(description="Чи є в документі рядок з ПДВ")


class LineMatch(BaseModel):
    """Какому товару справочника соответствует строка."""

    line_no: int
    product_code: str | None
    method: Literal["exact", "fuzzy", "llm", "human"] | None
    score: float | None = None  # похожесть для fuzzy, 0..1
    candidates: list[str] = Field(default_factory=list)  # коды-кандидаты, если не уверены


class Issue(BaseModel):
    """Найденная проблема. line_no = None — проблема всей накладной."""

    code: str
    message: str
    line_no: int | None = None
    severity: Literal["error", "warning"] = "error"


class ReviewDecision(BaseModel):
    """Ответ человека на паузе."""

    action: Literal["confirm", "reject"]
    products: dict[int, str] = Field(default_factory=dict)  # исправления: номер строки → код товара
    comment: str | None = None
