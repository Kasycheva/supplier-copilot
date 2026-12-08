"""Текст договора поставки из условий (terms) и эталон изменений между редакциями.

Договор = разделы → пункты. У каждого пункта есть ключ (например "payment.days"),
по ключу сравниваются редакции. Номер пункта («3.1») вычисляется по порядку разделов,
поэтому добавление раздела сдвигает номера следующих — как в настоящих договорах.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from supplier_copilot.datagen.models import ContractChange, Dataset, Supplier, Terms
from supplier_copilot.datagen.money import fmt_money, fmt_qty, money


@dataclass
class Clause:
    key: str
    text: str
    number: str = ""


@dataclass
class Section:
    key: str
    title: str
    clauses: list[Clause]
    number: str = ""


@dataclass
class SpecRow:
    product: str
    name: str
    unit: str
    price: Decimal


@dataclass
class Contract:
    supplier: Supplier
    version: int
    terms: Terms
    sections: list[Section]
    spec: list[SpecRow]

    def clause(self, key: str) -> Clause | None:
        return next((c for s in self.sections for c in s.clauses if c.key == key), None)


_SINGULAR = {"календарних": "календарного", "робочих": "робочого", "банківських": "банківського"}


def _days(n: int, kind: str = "календарних") -> str:
    """«протягом 14 календарних днів», но «протягом 1 календарного дня» (и 21, 31)."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {_SINGULAR[kind]} дня"
    return f"{n} {kind} днів"


def build_contract(ds: Dataset, supplier: Supplier, version: int) -> Contract:
    t = supplier.terms(version)
    company = ds.company
    cur = company.currency_symbol
    rate = fmt_qty(company.vat_rate)
    sections: list[Section] = []

    sections.append(
        Section(
            "subject",
            "Предмет договору",
            [
                Clause(
                    "subject.main",
                    "Постачальник зобов'язується поставляти, а Покупець — приймати та оплачувати товар "
                    "згідно зі Специфікацією (Додаток 1), що є невід'ємною частиною цього Договору.",
                ),
                Clause(
                    "subject.locations",
                    "Поставка здійснюється на об'єкти Покупця: "
                    + "; ".join(f"{loc.name} ({loc.address})" for loc in company.locations)
                    + ".",
                ),
            ],
        )
    )

    if not supplier.vat_payer:
        vat_text = "Постачальник не є платником ПДВ. Ціни у Специфікації зазначені без ПДВ, ПДВ не нараховується."
    elif t.prices_include_vat:
        vat_text = f"Ціни у Специфікації зазначені з урахуванням ПДВ за ставкою {rate}%."
    else:
        vat_text = f"Ціни у Специфікації зазначені без ПДВ. ПДВ за ставкою {rate}% нараховується додатково."
    if t.price_change == "fixed":
        change_text = "Ціни є незмінними протягом строку дії цієї редакції Договору."
    else:
        change_text = (
            f"Постачальник має право змінити ціни на товар, письмово повідомивши Покупця "
            f"не пізніше ніж за {_days(t.notice_days)} до дати зміни."
        )
    sections.append(
        Section(
            "price",
            "Ціна товару",
            [
                Clause("price.vat", vat_text),
                Clause("price.change", change_text),
            ],
        )
    )

    sections.append(
        Section(
            "payment",
            "Порядок розрахунків",
            [
                Clause(
                    "payment.days",
                    f"Покупець оплачує кожну поставку протягом {_days(t.payment_days, 'банківських')} з дати поставки.",
                ),
                Clause(
                    "payment.basis",
                    "Підставою для оплати є видаткова накладна, підписана уповноваженими особами Сторін.",
                ),
            ],
        )
    )

    delivery = [
        Clause(
            "delivery.schedule",
            "Поставка здійснюється за графіком, погодженим Сторонами, транспортом Постачальника до об'єкта Покупця.",
        )
    ]
    if t.delivery_free_from is None:
        delivery.append(Clause("delivery.cost", "Доставка здійснюється за рахунок Постачальника."))
    else:
        delivery.append(
            Clause(
                "delivery.cost",
                f"Доставка безкоштовна при сумі поставки від {fmt_money(t.delivery_free_from)} {cur} "
                f"без ПДВ. При меншій сумі вартість доставки становить {fmt_money(t.delivery_fee)} {cur} без ПДВ.",
            )
        )
    if t.min_order is not None:
        delivery.append(
            Clause(
                "delivery.min_order",
                f"Мінімальна сума однієї поставки становить {fmt_money(t.min_order)} {cur} без ПДВ.",
            )
        )
    sections.append(Section("delivery", "Умови поставки", delivery))

    sections.append(
        Section(
            "acceptance",
            "Приймання товару",
            [
                Clause(
                    "acceptance.quantity",
                    f"Приймання за кількістю здійснюється в момент поставки. У разі розбіжностей "
                    f"складається акт про розбіжності. Претензії щодо кількості приймаються протягом "
                    f"{_days(t.claim_quantity_days)} з дати поставки.",
                ),
                Clause(
                    "acceptance.quality",
                    f"Претензії щодо якості товару приймаються протягом "
                    f"{_days(t.claim_quality_days, 'робочих')} з дати поставки.",
                ),
            ],
        )
    )

    if t.discount:
        group = next(g.name for c in ds.catalog.categories for g in c.groups if g.code == t.discount.group)
        sections.append(
            Section(
                "discount",
                "Знижки",
                [
                    Clause(
                        "discount.volume",
                        f"При поставці від {t.discount.min_units} одиниць товару групи «{group}» в одній поставці "
                        f"Постачальник надає знижку {fmt_qty(t.discount.percent)}% на товар цієї групи. "
                        "Знижка відображається окремим рядком у видатковій накладній.",
                    ),
                ],
            )
        )

    liability = [
        Clause(
            "liability.general",
            "За невиконання або неналежне виконання зобов'язань Сторони несуть "
            "відповідальність згідно з чинним законодавством України.",
        )
    ]
    if t.late_penalty_percent is not None:
        liability.append(
            Clause(
                "liability.penalty",
                f"За прострочення поставки Постачальник сплачує пеню у розмірі "
                f"{fmt_qty(t.late_penalty_percent)}% від вартості непоставленого товару за кожен день прострочення.",
            )
        )
    sections.append(Section("liability", "Відповідальність сторін", liability))

    fm = {
        "a": "Сторони звільняються від відповідальності за невиконання зобов'язань, якщо воно сталося внаслідок "
        "обставин непереборної сили, підтверджених Торгово-промисловою палатою України.",
        "b": "У разі настання обставин непереборної сили (форс-мажору), засвідчених Торгово-промисловою палатою "
        "України, Сторона, яка не може виконати зобов'язання, звільняється від відповідальності за таке невиконання.",
    }[t.force_majeure]
    sections.append(Section("force_majeure", "Форс-мажор", [Clause("force_majeure.text", fm)]))

    sections.append(
        Section(
            "term",
            "Строк дії договору",
            [
                Clause(
                    "term.validity",
                    "Договір діє до 31.12.2026. Зміни до Договору оформлюються новою редакцією, підписаною Сторонами.",
                ),
            ],
        )
    )

    for s_no, section in enumerate(sections, start=1):
        section.number = str(s_no)
        for c_no, clause in enumerate(section.clauses, start=1):
            clause.number = f"{s_no}.{c_no}"

    spec = []
    for item in supplier.spec:
        price = item.price_v2 if version == 2 else item.price_v1
        if price is not None:
            spec.append(SpecRow(item.product, item.name, ds.product(item.product).unit, price))
    return Contract(supplier, version, t, sections, spec)


# ---------- сравнение редакций (эталон) ----------

_TOPICS = {
    "price.vat": "ПДВ у цінах",
    "price.change": "зміна цін постачальником",
    "payment.days": "строк оплати",
    "delivery.cost": "вартість доставки",
    "delivery.min_order": "мінімальна сума поставки",
    "acceptance.quantity": "строк претензій за кількістю",
    "acceptance.quality": "строк претензій за якістю",
    "discount.volume": "знижка за обсяг",
    "liability.penalty": "пеня за прострочення поставки",
    "force_majeure.text": "форс-мажор",
}


def _assess(key: str, t1: Terms, t2: Terms, added: bool, removed: bool) -> str:
    """Оценка изменения с точки зрения покупателя: good / bad / neutral."""
    if key == "price.vat":
        return "bad" if t1.prices_include_vat and not t2.prices_include_vat else "neutral"
    if key == "price.change":
        return "bad" if t2.price_change == "notice" else "good"
    if key == "payment.days":
        return "good" if t2.payment_days > t1.payment_days else "bad"
    if key == "delivery.cost":
        free1 = t1.delivery_free_from or Decimal(0)
        free2 = t2.delivery_free_from or Decimal(0)
        return "bad" if free2 > free1 else "good"
    if key == "delivery.min_order":
        return "bad" if added else "good"
    if key == "acceptance.quantity":
        return "bad" if t2.claim_quantity_days < t1.claim_quantity_days else "good"
    if key == "acceptance.quality":
        return "bad" if t2.claim_quality_days < t1.claim_quality_days else "good"
    if key == "discount.volume":
        return "good" if added else "bad"
    if key == "liability.penalty":
        return "good" if added else "bad"
    return "neutral"


def compare_contracts(ds: Dataset, supplier: Supplier) -> list[ContractChange]:
    c1, c2 = build_contract(ds, supplier, 1), build_contract(ds, supplier, 2)
    changes: list[ContractChange] = []

    keys1 = [c.key for s in c1.sections for c in s.clauses]
    keys2 = [c.key for s in c2.sections for c in s.clauses]
    for key in dict.fromkeys(keys1 + keys2):
        a, b = c1.clause(key), c2.clause(key)
        if a and b and a.text == b.text:
            continue
        kind = "added" if a is None else "removed" if b is None else "changed"
        changes.append(
            ContractChange(
                supplier=supplier.code,
                change=kind,
                assessment=_assess(key, c1.terms, c2.terms, kind == "added", kind == "removed"),
                topic=_TOPICS.get(key, key),
                clause_v1=a.number if a else None,
                clause_v2=b.number if b else None,
                quote_v1=a.text if a else None,
                quote_v2=b.text if b else None,
            )
        )

    # Разделы, у которых сменился только номер
    titles1 = {s.key: s for s in c1.sections}
    for s2 in c2.sections:
        s1 = titles1.get(s2.key)
        if s1 and s1.number != s2.number:
            changes.append(
                ContractChange(
                    supplier=supplier.code,
                    change="renumbered",
                    assessment="neutral",
                    topic=f"розділ «{s2.title}» перенумеровано",
                    clause_v1=s1.number,
                    clause_v2=s2.number,
                    quote_v1=None,
                    quote_v2=None,
                )
            )

    # Специфікація: сравниваем цены, приведённые к цене с ПДВ
    rate = ds.company.vat_rate

    def with_vat(price: Decimal, t: Terms) -> Decimal:
        if not supplier.vat_payer or t.prices_include_vat:
            return price
        return money(price * (100 + rate) / 100)

    spec1 = {r.product: r for r in c1.spec}
    spec2 = {r.product: r for r in c2.spec}
    for product in dict.fromkeys([*spec1, *spec2]):
        r1, r2 = spec1.get(product), spec2.get(product)
        name = ds.product(product).name
        if r1 and r2:
            g1, g2 = with_vat(r1.price, c1.terms), with_vat(r2.price, c2.terms)
            if r1.price == r2.price and g1 == g2:
                continue
            assessment = "bad" if g2 > g1 else "good" if g2 < g1 else "neutral"
            note = f"ціна з ПДВ {fmt_money(g1)} → {fmt_money(g2)}" if supplier.vat_payer else ""
            changes.append(
                ContractChange(
                    supplier=supplier.code,
                    change="changed",
                    assessment=assessment,
                    topic=f"ціна: {name}" + (f" ({note})" if note else ""),
                    clause_v1="Додаток 1",
                    clause_v2="Додаток 1",
                    quote_v1=f"{r1.name} — {fmt_money(r1.price)}",
                    quote_v2=f"{r2.name} — {fmt_money(r2.price)}",
                )
            )
        else:
            row = r1 or r2
            changes.append(
                ContractChange(
                    supplier=supplier.code,
                    change="added" if r2 else "removed",
                    assessment="neutral",
                    topic=f"позиція специфікації: {name}",
                    clause_v1="Додаток 1" if r1 else None,
                    clause_v2="Додаток 1" if r2 else None,
                    quote_v1=f"{row.name} — {fmt_money(row.price)}" if r1 else None,
                    quote_v2=f"{row.name} — {fmt_money(row.price)}" if r2 else None,
                )
            )
    return changes
