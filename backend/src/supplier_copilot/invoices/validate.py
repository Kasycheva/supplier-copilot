"""Крок графа «Перевірити накладну»: арифметика й ПДВ.

Модель тут не потрібна — лише правила, які бухгалтер перевіряє очима.
Гроші — Decimal і округлення до копійок «половина вгору», як у бухгалтерії.

Правила:
    line_amount    сума рядка = кількість × ціна (для товарів і доставки)
    subtotal       «Разом без ПДВ» = сума всіх рядків
    vat_non_payer  неплатник ПДВ не повинен виставляти ПДВ
    vat            у платника ПДВ = Разом × ставка
    total          «Всього» = Разом + ПДВ
"""

from decimal import Decimal

from supplier_copilot.datagen.money import fmt_money, fmt_qty, money
from supplier_copilot.invoices.schemas import ExtractedInvoice, Issue


def check_invoice(invoice: ExtractedInvoice, vat_payer: bool, vat_rate: Decimal) -> list[Issue]:
    """Список знайдених проблем. Порожній список — накладна в порядку."""
    issues: list[Issue] = []

    for line in invoice.lines:
        if line.kind == "discount":
            continue  # у знижки немає «кількість × ціна»: це одна сума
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
