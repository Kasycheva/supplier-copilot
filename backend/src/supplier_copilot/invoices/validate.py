"""Крок графа «Перевірити накладну»: арифметика й ПДВ.

Модель тут не потрібна — лише правила, які бухгалтер перевіряє очима.
Гроші — Decimal і округлення до копійок «половина вгору», як у бухгалтерії.
Тексти повідомлень — з мовного пакета (data/lang/<мова>.yaml, розділ checks).

Правила:
    line_amount    сума рядка = кількість × ціна (для товарів і доставки)
    subtotal       «Разом без ПДВ» = сума всіх рядків
    vat_non_payer  неплатник ПДВ не повинен виставляти ПДВ
    vat_rate       надрукована ставка рядка = ставка товару з довідника (якщо в накладній є колонка ставки)
    vat            у платника ПДВ = Разом × ставка; за різних ставок — сума ПДВ за кожною ставкою окремо
    total          «Всього» = Разом + ПДВ
"""

from decimal import Decimal

from supplier_copilot.datagen.money import money, vat_of
from supplier_copilot.invoices.schemas import ExtractedInvoice, Issue
from supplier_copilot.lang import Lang


def check_invoice(
    invoice: ExtractedInvoice,
    vat_payer: bool,
    vat_rate: Decimal,
    L: Lang,
    product_rates: dict[int, tuple[str, Decimal]] | None = None,
) -> list[Issue]:
    """Список знайдених проблем. Порожній список — накладна в порядку.

    vat_rate — основна ставка компанії; product_rates — {номер рядка: (назва товару, його ставка)}.
    """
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
                    message=L.t(
                        "checks.line_amount",
                        n=line.line_no,
                        qty=L.qty(line.qty),
                        price=L.money(line.price),
                        expected=L.money(expected),
                        amount=L.money(line.amount),
                    ),
                )
            )

    lines_sum = sum((line.amount for line in invoice.lines), Decimal(0))
    if lines_sum != invoice.subtotal:
        issues.append(
            Issue(
                code="subtotal",
                message=L.t("checks.subtotal", lines=L.money(lines_sum), subtotal=L.money(invoice.subtotal)),
            )
        )

    if not vat_payer and invoice.vat > 0:
        issues.append(Issue(code="vat_non_payer", message=L.t("checks.vat_non_payer", vat=L.money(invoice.vat))))

    printed = [ln for ln in invoice.lines if ln.vat_rate is not None]
    for line in printed:
        name, rate = (product_rates or {}).get(line.line_no, (None, None))
        if line.kind == "goods" and rate is not None and line.vat_rate != rate:
            issues.append(
                Issue(
                    code="vat_rate",
                    line_no=line.line_no,
                    message=L.t(
                        "checks.vat_rate",
                        n=line.line_no,
                        rate=L.rate(line.vat_rate),
                        product=name,
                        expected=L.rate(rate),
                    ),
                )
            )

    if vat_payer and printed:
        # Ставки надруковані в рядках: ПДВ рахуємо окремо за кожною ставкою
        bases: dict[Decimal, Decimal] = {}
        for line in invoice.lines:
            r = line.vat_rate if line.vat_rate is not None else vat_rate
            bases[r] = bases.get(r, Decimal(0)) + line.amount
        expected_vat = sum((vat_of(b, r) for r, b in bases.items()), Decimal(0))
        if expected_vat != invoice.vat:
            issues.append(
                Issue(
                    code="vat",
                    message=L.t("checks.vat_by_line", expected=L.money(expected_vat), vat=L.money(invoice.vat)),
                )
            )
    elif vat_payer:
        expected_vat = vat_of(invoice.subtotal, vat_rate)
        if expected_vat != invoice.vat:
            issues.append(
                Issue(
                    code="vat",
                    message=L.t(
                        "checks.vat",
                        rate=L.rate(vat_rate),
                        subtotal=L.money(invoice.subtotal),
                        expected=L.money(expected_vat),
                        vat=L.money(invoice.vat),
                    ),
                )
            )

    if invoice.subtotal + invoice.vat != invoice.total:
        issues.append(
            Issue(
                code="total",
                message=L.t(
                    "checks.total",
                    subtotal=L.money(invoice.subtotal),
                    vat=L.money(invoice.vat),
                    sum=L.money(invoice.subtotal + invoice.vat),
                    total=L.money(invoice.total),
                ),
            )
        )

    return issues
