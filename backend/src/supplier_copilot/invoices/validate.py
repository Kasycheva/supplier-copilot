"""Шаг графа «Проверить накладную»: арифметика и ПДВ.

Модель здесь не нужна — только правила, которые бухгалтер проверяет глазами.
Деньги — Decimal и округление до копеек «половина вверх», как в бухгалтерии.

Правила:
    line_amount    сумма строки = кількість × ціна (для товаров и доставки)
    subtotal       «Разом без ПДВ» = сумма всех строк
    vat_non_payer  неплательщик ПДВ не должен выставлять ПДВ
    vat            у плательщика ПДВ = Разом × ставка
    total          «Всього» = Разом + ПДВ
"""

from decimal import Decimal

from supplier_copilot.datagen.money import fmt_money, fmt_qty, money
from supplier_copilot.invoices.schemas import ExtractedInvoice, Issue


def check_invoice(invoice: ExtractedInvoice, vat_payer: bool, vat_rate: Decimal) -> list[Issue]:
    """Список найденных проблем. Пустой список — накладная в порядке."""
    issues: list[Issue] = []

    for line in invoice.lines:
        if line.kind == "discount":
            continue  # у скидки нет «кількість × ціна»: это одна сумма
        expected = money(line.qty * line.price)
        if expected != line.amount:
            issues.append(
                Issue(
                    code="line_amount",
                    line_no=line.line_no,
                    message=(
                        f"Рядок {line.line_no}: {fmt_qty(line.qty)} × {fmt_money(line.price)} = "
                        f"{fmt_money(expected)}, а в накладній {fmt_money(line.amount)}"
                    ),
                )
            )

    lines_sum = sum((line.amount for line in invoice.lines), Decimal(0))
    if lines_sum != invoice.subtotal:
        issues.append(
            Issue(
                code="subtotal",
                message=f"Сума рядків {fmt_money(lines_sum)}, а «Разом без ПДВ» {fmt_money(invoice.subtotal)}",
            )
        )

    if not vat_payer and invoice.vat > 0:
        issues.append(
            Issue(
                code="vat_non_payer",
                message=f"Постачальник не є платником ПДВ, але нараховано ПДВ {fmt_money(invoice.vat)}",
            )
        )

    if vat_payer:
        expected_vat = money(invoice.subtotal * vat_rate / 100)
        if expected_vat != invoice.vat:
            issues.append(
                Issue(
                    code="vat",
                    message=(
                        f"ПДВ {fmt_qty(vat_rate)}% від {fmt_money(invoice.subtotal)} = {fmt_money(expected_vat)}, "
                        f"а в накладній {fmt_money(invoice.vat)}"
                    ),
                )
            )

    if invoice.subtotal + invoice.vat != invoice.total:
        issues.append(
            Issue(
                code="total",
                message=(
                    f"{fmt_money(invoice.subtotal)} + ПДВ {fmt_money(invoice.vat)} = "
                    f"{fmt_money(invoice.subtotal + invoice.vat)}, а «Всього» {fmt_money(invoice.total)}"
                ),
            )
        )

    return issues
