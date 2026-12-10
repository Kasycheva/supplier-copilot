"""Гроші рахуємо в Decimal, а не float: 0.1 + 0.2 у float дає 0.30000000000000004."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(value: Decimal | int | str) -> Decimal:
    """Округлення до копійок за правилом «половина вгору», як у бухгалтерії."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def vat_of(amount: Decimal, rate: Decimal) -> Decimal:
    """ПДВ із суми без ПДВ."""
    return money(amount * rate / 100)


def without_vat(price_with_vat: Decimal, rate: Decimal) -> Decimal:
    """Ціна без ПДВ із ціни з ПДВ."""
    return money(price_with_vat * 100 / (100 + rate))
