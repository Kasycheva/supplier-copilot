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


def fmt_money(value: Decimal) -> str:
    """1150.5 → '1 150,50' (український формат: пробіл між тисячами, кома)."""
    sign = "-" if value < 0 else ""
    whole, frac = f"{abs(money(value)):.2f}".split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return f"{sign}{' '.join(groups)},{frac}"


def fmt_qty(value: Decimal) -> str:
    """25 → '25', 23.4 → '23,4'."""
    text = f"{value.normalize():f}"
    return text.replace(".", ",")
