"""Форма даних накладної на кожному кроці графа.

Та сама модель описує результат і коду (pdfplumber), і моделі (Gemini):
модель зобов'язана повернути JSON саме цієї форми (structured output).
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field


def _plain_number(value: Any) -> Any:
    """Число, яке модель могла написати з валютою чи відсотком: '€36.16', '23%', '1,150.00', '1 150,00'.

    Лише відкидає зайві символи й розділювачі тисяч; сума не змінюється.
    """
    if not isinstance(value, str):
        return value
    text = re.sub(r"[^\d,.\-]", "", value)
    if "," in text and "." in text:  # останній розділювач — десятковий, інший — тисяч
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        text = text.replace(thousands, "").replace(decimal, ".")
    elif "," in text:
        head, _, tail = text.rpartition(",")
        text = f"{head.replace(',', '')}.{tail}" if len(tail) <= 2 else text.replace(",", "")
    return text


Number = Annotated[Decimal, BeforeValidator(_plain_number)]


class ExtractedLine(BaseModel):
    line_no: int = Field(description="Номер рядка в таблиці накладної, з 1")
    kind: Literal["goods", "discount", "delivery"] = Field(
        description="goods — товар; discount — рядок знижки (сума від'ємна); delivery — доставка"
    )
    written_name: str = Field(description="Найменування точно як написано в накладній")
    unit: str = Field(description="Одиниця виміру як написано (кг, шт, мішок...); для знижки — порожньо")
    qty: Number = Field(description="Кількість; для знижки 1")
    price: Number = Field(description="Ціна без ПДВ за одиницю; для знижки дорівнює сумі")
    amount: Number = Field(description="Сума рядка без ПДВ точно як надрукована (навіть якщо з помилкою)")
    vat_rate: Number | None = Field(
        default=None, description="Ставка ПДВ рядка у відсотках, якщо в накладній є така колонка; інакше null"
    )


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
    subtotal: Number = Field(description="Разом без ПДВ; якщо ПДВ немає — загальна сума")
    vat: Number = Field(description="Сума ПДВ; 0, якщо ПДВ не вказано")
    total: Number = Field(description="Всього до сплати")
    vat_shown: bool = Field(description="Чи є в документі рядок з ПДВ")


class LineMatch(BaseModel):
    """Якому товару довідника відповідає рядок."""

    line_no: int
    product_code: str | None
    method: Literal["exact", "fuzzy", "llm", "human"] | None
    score: float | None = None  # схожість для fuzzy, 0..1
    candidates: list[str] = Field(default_factory=list)  # коди-кандидати, якщо не впевнені


class Issue(BaseModel):
    """Знайдена проблема. line_no = None — проблема всієї накладної."""

    code: str
    message: str
    line_no: int | None = None
    severity: Literal["error", "warning"] = "error"


class ReviewDecision(BaseModel):
    """Відповідь людини на паузі."""

    action: Literal["confirm", "reject"]
    products: dict[int, str] = Field(default_factory=dict)  # виправлення: номер рядка → код товару
    comment: str | None = None
