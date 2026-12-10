"""Мовний пакет документів: data/lang/<мова>.yaml.

Усе, що залежить від мови й країни клієнта, береться звідси, а не з коду:
формат чисел і дат, назви місяців, підписи в накладних, договорах і актах, шаблони пунктів договору,
тексти розбіжностей і перевірок, а також регулярні вирази розпізнавачів.
Генератор документів і розпізнавачі читають той самий файл, тому вони не розходяться.

Новий клієнт іншою мовою = новий файл data/lang/<мова>.yaml, без змін у коді.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any

import yaml

from supplier_copilot.config import DATA_ROOT
from supplier_copilot.datagen.money import money

LANG_ROOT = DATA_ROOT / "lang"


class NotRecognized(Exception):
    """Документ не можна надійно розібрати кодом — потрібна модель."""


class Lang:
    def __init__(self, code: str, data: dict[str, Any]):
        self.code = code
        self.data = data
        number = data["number"]
        self.thousands: str = number["thousands"]
        self.decimal: str = number["decimal"]
        self.months: list[str] = data["dates"]["months"]
        self._month_no = {m.lower(): i for i, m in enumerate(self.months, start=1)}

    # ---------- тексти ----------

    def raw(self, key: str) -> Any:
        """Значення за ключем «invoice.title» як є (рядок, список, словник)."""
        node: Any = self.data
        parts = key.split(".")
        while parts:
            # Ключі пунктів договору самі містять крапку («payment.days»): пробуємо найдовший збіг
            for size in range(len(parts), 0, -1):
                name = ".".join(parts[:size])
                if isinstance(node, dict) and name in node:
                    node, parts = node[name], parts[size:]
                    break
            else:
                raise KeyError(key)
        return node

    def t(self, key: str, **values: Any) -> str:
        """Шаблон за ключем, заповнений значеннями: t("invoice.title", number="ЗО-00001")."""
        return self.raw(key).format(**values)

    def has(self, key: str) -> bool:
        try:
            self.raw(key)
        except (KeyError, TypeError):
            return False
        return True

    # ---------- числа ----------

    def money(self, value: Decimal) -> str:
        """1150.5 → '1 150,50' (uk) або '1,150.50' (en)."""
        sign = "-" if value < 0 else ""
        whole, frac = f"{abs(money(value)):.2f}".split(".")
        groups = []
        while whole:
            groups.insert(0, whole[-3:])
            whole = whole[:-3]
        return f"{sign}{self.thousands.join(groups)}{self.decimal}{frac}"

    def qty(self, value: Decimal) -> str:
        """25 → '25'; 23.4 → '23,4' (uk) або '23.4' (en)."""
        return f"{Decimal(value).normalize():f}".replace(".", self.decimal)

    def rate(self, value: Decimal) -> str:
        """Ставка ПДВ: 20 → '20', 13.5 → '13,5' (uk) або '13.5' (en)."""
        return self.qty(value)

    def cur(self, value: Decimal, symbol: str) -> str:
        """Сума з валютою за звичаєм мови: '1 150,50 грн' або '€1,150.50'."""
        return self.t("number.with_currency", amount=self.money(value), cur=symbol)

    def parse_amount(self, text: str) -> Decimal:
        """'1 150,00 грн' → 1150.00; '€1,150.00' → 1150.00; '-325,20' → -325.20."""
        cleaned = text.replace(" ", " ").replace(" ", "")
        if self.thousands.strip():
            cleaned = cleaned.replace(self.thousands, "")
        cleaned = re.sub(r"[^\d\-" + re.escape(self.decimal) + "]", "", cleaned).replace(self.decimal, ".")
        try:
            return Decimal(cleaned)
        except InvalidOperation as e:
            raise NotRecognized(f"не число: {text!r}") from e

    # ---------- дати ----------

    def short_date(self, d: date) -> str:
        return d.strftime(self.data["dates"]["short"])

    def long_date(self, d: date) -> str:
        return self.t("dates.long", d=d.day, dd=f"{d.day:02d}", month=self.months[d.month - 1], yyyy=d.year)

    def month_no(self, name: str) -> int | None:
        return self._month_no.get(name.lower())

    def date_from_match(self, m: re.Match) -> date | None:
        """Дата з груп day / month / year, знайдених виразом {long_date}."""
        month = self.month_no(m.group("month"))
        return date(int(m.group("year")), month, int(m.group("day"))) if month else None

    def days(self, n: int, kind: str) -> str:
        """«14 календарних днів», «1 календарного дня» / «14 calendar days», «1 calendar day»."""
        forms = self.data["days"][kind]
        one = n % 10 == 1 and n % 100 != 11 if self.data["days"]["rule"] == "uk" else n == 1
        return f"{n} {forms['one' if one else 'many']}"

    # ---------- розпізнавання ----------

    @property
    def amount_rx(self) -> str:
        t, d = re.escape(self.thousands), re.escape(self.decimal)
        return rf"-?\d{{1,3}}(?:{t}\d{{3}})*{d}\d{{2}}"

    @property
    def short_date_rx(self) -> str:
        fmt = self.data["dates"]["short"]
        rx = re.escape(fmt)
        for code, part in (("%d", r"\d{2}"), ("%m", r"\d{2}"), ("%Y", r"\d{4}")):
            rx = rx.replace(re.escape(code), part)
        return rx

    @property
    def long_date_rx(self) -> str:
        rx = re.escape(self.raw("dates.long")).replace(r"\ ", " ")
        for name, part in (
            ("dd", r"(?P<day>\d{1,2})"),
            ("d", r"(?P<day>\d{1,2})"),
            ("month", r"(?P<month>\w+)"),
            ("yyyy", r"(?P<year>\d{4})"),
        ):
            rx = rx.replace(re.escape("{" + name + "}"), part)
        return rx.replace(" ", r"\s+")

    def rx(self, key: str, flags: int = 0) -> re.Pattern:
        """Регулярний вираз із пакета: {amount}, {date}, {long_date} замінюються форматом цієї мови."""
        pattern = (
            self.raw(key)
            .replace("{amount}", self.amount_rx)
            .replace("{date}", self.short_date_rx)
            .replace("{long_date}", self.long_date_rx)
        )
        return re.compile(pattern, flags)

    def parse_short_date(self, text: str) -> date:
        from datetime import datetime

        return datetime.strptime(text, self.data["dates"]["short"]).date()


@lru_cache
def get_lang(code: str) -> Lang:
    path = LANG_ROOT / f"{code}.yaml"
    with path.open(encoding="utf-8") as f:
        return Lang(code, yaml.safe_load(f))
