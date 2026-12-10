"""Текст договору поставки з умов (terms) і еталон змін між редакціями.

Договір = розділи → пункти. Кожен пункт має ключ (наприклад "payment.days"),
за ключем порівнюються редакції. Номер пункту («3.1») обчислюється за порядком розділів,
тому додавання розділу зсуває номери наступних — як у справжніх договорах.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from supplier_copilot.datagen.models import ContractChange, Dataset, Supplier, Terms
from supplier_copilot.datagen.money import money
from supplier_copilot.lang import get_lang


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
    vat_rate: Decimal


@dataclass
class Contract:
    supplier: Supplier
    version: int
    terms: Terms
    sections: list[Section]
    spec: list[SpecRow]

    def clause(self, key: str) -> Clause | None:
        return next((c for s in self.sections for c in s.clauses if c.key == key), None)


def build_contract(ds: Dataset, supplier: Supplier, version: int) -> Contract:
    """Текст договору з умов. Формулювання — з мовного пакета (data/lang/<мова>.yaml)."""
    t = supplier.terms(version)
    company = ds.company
    L = get_lang(company.language)
    cur = company.currency_symbol
    rate = L.rate(company.vat_rate)

    def clause(key: str, **values) -> Clause:
        return Clause(key, L.t(f"contract.clauses.{key}", **values))

    def section(key: str, clauses: list[Clause]) -> Section:
        return Section(key, L.t(f"contract.sections.{key}"), clauses)

    sections: list[Section] = []
    locations = "; ".join(L.t("contract.location", name=loc.name, address=loc.address) for loc in company.locations)
    sections.append(section("subject", [clause("subject.main"), clause("subject.locations", locations=locations)]))

    by_line = "_by_line" if company.vat_by_line else ""
    if not supplier.vat_payer:
        vat = L.t("contract.clauses.price.vat_non_payer")
    elif t.prices_include_vat:
        vat = L.t(f"contract.clauses.price.vat_included{by_line}", rate=rate)
    else:
        vat = L.t(f"contract.clauses.price.vat_excluded{by_line}", rate=rate)
    if t.price_change == "fixed":
        change = L.t("contract.clauses.price.fixed")
    else:
        change = L.t("contract.clauses.price.notice", days=L.days(t.notice_days, "calendar"))
    sections.append(section("price", [Clause("price.vat", vat), Clause("price.change", change)]))

    sections.append(
        section(
            "payment",
            [clause("payment.days", days=L.days(t.payment_days, "banking")), clause("payment.basis")],
        )
    )

    delivery = [clause("delivery.schedule")]
    if t.delivery_free_from is None:
        delivery.append(Clause("delivery.cost", L.t("contract.clauses.delivery.free")))
    else:
        text = L.t(
            "contract.clauses.delivery.threshold",
            free_from=L.money(t.delivery_free_from),
            fee=L.money(t.delivery_fee),
            cur=cur,
        )
        delivery.append(Clause("delivery.cost", text))
    if t.min_order is not None:
        delivery.append(clause("delivery.min_order", amount=L.money(t.min_order), cur=cur))
    sections.append(section("delivery", delivery))

    sections.append(
        section(
            "acceptance",
            [
                clause("acceptance.quantity", days=L.days(t.claim_quantity_days, "calendar")),
                clause("acceptance.quality", days=L.days(t.claim_quality_days, "working")),
            ],
        )
    )

    if t.discount:
        group = next(g.name for c in ds.catalog.categories for g in c.groups if g.code == t.discount.group)
        sections.append(
            section(
                "discount",
                [
                    clause(
                        "discount.volume",
                        min_units=t.discount.min_units,
                        group=group,
                        percent=L.qty(t.discount.percent),
                    )
                ],
            )
        )

    liability = [clause("liability.general")]
    if t.late_penalty_percent is not None:
        liability.append(clause("liability.penalty", percent=L.qty(t.late_penalty_percent)))
    sections.append(section("liability", liability))

    fm = L.t(f"contract.clauses.force_majeure.{t.force_majeure}")
    sections.append(section("force_majeure", [Clause("force_majeure.text", fm)]))

    valid_to = L.short_date(date(supplier.contract.effective_v1.year, 12, 31))
    sections.append(section("term", [clause("term.validity", valid_to=valid_to)]))

    for s_no, sec in enumerate(sections, start=1):
        sec.number = str(s_no)
        for c_no, cl in enumerate(sec.clauses, start=1):
            cl.number = f"{s_no}.{c_no}"

    spec = []
    for item in supplier.spec:
        price = item.price_v2 if version == 2 else item.price_v1
        if price is not None:
            spec.append(
                SpecRow(item.product, item.name, ds.product(item.product).unit, price, ds.product_rate(item.product))
            )
    return Contract(supplier, version, t, sections, spec)


# ---------- порівняння редакцій (еталон) ----------


def _assess(key: str, t1: Terms, t2: Terms, added: bool, removed: bool) -> str:
    """Оцінка зміни з погляду покупця: good / bad / neutral."""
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
    L = get_lang(ds.company.language)
    topics = L.raw("contract.topics")
    annex = L.t("contract.annex")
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
                topic=topics.get(key, key),
                clause_v1=a.number if a else None,
                clause_v2=b.number if b else None,
                quote_v1=a.text if a else None,
                quote_v2=b.text if b else None,
            )
        )

    # Розділи, у яких змінився лише номер
    titles1 = {s.key: s for s in c1.sections}
    for s2 in c2.sections:
        s1 = titles1.get(s2.key)
        if s1 and s1.number != s2.number:
            changes.append(
                ContractChange(
                    supplier=supplier.code,
                    change="renumbered",
                    assessment="neutral",
                    topic=L.t("contract.renumbered", title=s2.title),
                    clause_v1=s1.number,
                    clause_v2=s2.number,
                    quote_v1=None,
                    quote_v2=None,
                )
            )

    # Специфікація: порівнюємо ціни, приведені до ціни з ПДВ (за ставкою кожного товару)
    def with_vat(row: SpecRow, t: Terms) -> Decimal:
        if not supplier.vat_payer or t.prices_include_vat:
            return row.price
        return money(row.price * (100 + row.vat_rate) / 100)

    def quote(row: SpecRow) -> str:
        return L.t("contract.spec_quote", name=row.name, price=L.money(row.price))

    spec1 = {r.product: r for r in c1.spec}
    spec2 = {r.product: r for r in c2.spec}
    for product in dict.fromkeys([*spec1, *spec2]):
        r1, r2 = spec1.get(product), spec2.get(product)
        name = ds.product(product).name
        if r1 and r2:
            g1, g2 = with_vat(r1, c1.terms), with_vat(r2, c2.terms)
            if r1.price == r2.price and g1 == g2:
                continue
            assessment = "bad" if g2 > g1 else "good" if g2 < g1 else "neutral"
            note = L.t("contract.price_note", old=L.money(g1), new=L.money(g2)) if supplier.vat_payer else ""
            changes.append(
                ContractChange(
                    supplier=supplier.code,
                    change="changed",
                    assessment=assessment,
                    topic=L.t("contract.price_topic", name=name) + (f" ({note})" if note else ""),
                    clause_v1=annex,
                    clause_v2=annex,
                    quote_v1=quote(r1),
                    quote_v2=quote(r2),
                )
            )
        else:
            row = r1 or r2
            changes.append(
                ContractChange(
                    supplier=supplier.code,
                    change="added" if r2 else "removed",
                    assessment="neutral",
                    topic=L.t("contract.spec_topic", name=name),
                    clause_v1=annex if r1 else None,
                    clause_v2=annex if r2 else None,
                    quote_v1=quote(row) if r1 else None,
                    quote_v2=quote(row) if r2 else None,
                )
            )
    return changes
