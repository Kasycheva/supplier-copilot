"""Шаг графа «Проверить накладную». ✍️ ЭТОТ ФАЙЛ ПИШЕТ МАРИЯ.

Задача: найти в распознанной накладной арифметические ошибки и ошибки ПДВ.
Модель здесь не нужна — только обычные правила, которые бухгалтер проверяет глазами.

Как понять, что готово:
    cd backend
    uv run pytest tests/test_validate.py -v
Когда все тесты станут зелёными (PASSED), удалите строку `pytestmark = ...` в начале tests/test_validate.py.

Подсказки по синтаксису Python (с аналогиями из JavaScript):

    issues = []                          # const issues = []
    issues.append(Issue(...))            # issues.push({...})
    for line in invoice.lines:           # for (const line of invoice.lines) {
        if line.kind == "goods":         #   if (line.kind === "goods") {
            ...                          #   }  ← блоки задаются отступом, а не { }
    total = sum(x.amount for x in lst)   # lst.reduce((s, x) => s + x.amount, 0)
    a != b                               # a !== b
    not vat_payer                        # !vatPayer
    f"Рядок {n}: сума {x}"               # `Рядок ${n}: сума ${x}`

Деньги — Decimal (как калькулятор, без ошибок float). Для округления до копеек:
    money(qty * price)                   # 8 × 1150.00 → Decimal("9200.00")
"""

from decimal import Decimal

from supplier_copilot.datagen.money import money  # noqa: F401  (пригодится)
from supplier_copilot.invoices.schemas import ExtractedInvoice, Issue


def check_invoice(invoice: ExtractedInvoice, vat_payer: bool, vat_rate: Decimal) -> list[Issue]:
    """Возвращает список найденных проблем. Пустой список = накладная в порядке.

    invoice    — распознанная накладная: invoice.lines, invoice.subtotal, invoice.vat, invoice.total
    vat_payer  — является ли поставщик плательщиком ПДВ (из справочника)
    vat_rate   — ставка ПДВ в процентах, например Decimal("20")

    Нужно проверить 5 правил. Для каждой проблемы — Issue(code=..., message=..., line_no=...):

    1. code="line_amount": для каждой строки kind "goods" или "delivery"
       сумма строки (line.amount) должна быть равна money(line.qty * line.price).
       Укажите line_no=line.line_no.
    2. code="subtotal": сумма всех line.amount должна быть равна invoice.subtotal.
    3. code="vat_non_payer": если поставщик НЕ плательщик ПДВ, а invoice.vat больше нуля.
    4. code="vat": если поставщик плательщик ПДВ, invoice.vat должен быть равен
       money(invoice.subtotal * vat_rate / 100).
    5. code="total": invoice.subtotal + invoice.vat должно быть равно invoice.total.

    message — понятный человеку текст по-украински, например:
       "Рядок 3: 5 × 310,00 = 1 550,00, а в накладній 1 650,00"
    """
    issues: list[Issue] = []
    # TODO (Мария): правило 1 — суммы строк
    # TODO (Мария): правило 2 — разом без ПДВ
    # TODO (Мария): правило 3 — ПДВ у неплатника
    # TODO (Мария): правило 4 — сума ПДВ
    # TODO (Мария): правило 5 — всього до сплати
    return issues
