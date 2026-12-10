"""Симуляція пів року закупівель: поставки → накладні → закладені розбіжності → еталон.

Ідея: спершу будуємо «правильну» накладну за договором, потім псуємо її за сценарієм.
Переплата = підсумок зіпсованої накладної − підсумок правильної. Так еталон рахується тим самим
способом для будь-яких видів помилок.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from supplier_copilot.datagen.models import (
    Act,
    ActLine,
    Dataset,
    Discrepancy,
    Invoice,
    InvoiceLine,
    Scenario,
    Supplier,
)
from supplier_copilot.datagen.money import money, vat_of, without_vat
from supplier_copilot.lang import get_lang


@dataclass
class Item:
    """Позиція поставки до розрахунку цін."""

    product: str
    qty: Decimal
    name: str
    price: Decimal | None = None  # задана явно лише для товарів поза договором


@dataclass
class Result:
    invoices: list[Invoice] = field(default_factory=list)
    acts: list[Act] = field(default_factory=list)
    discrepancies: list[Discrepancy] = field(default_factory=list)


class Simulator:
    def __init__(self, ds: Dataset):
        self.ds = ds
        self.rng = random.Random(ds.company.seed)
        self.L = get_lang(ds.company.language)
        self.groups = {p.code: p.group for p in ds.catalog.products}

    # ---------- ціни та умови ----------

    def version(self, supplier: Supplier, day: date) -> int:
        return 2 if day >= supplier.contract.effective_v2 else 1

    def contract_price(self, supplier: Supplier, product: str, day: date, version: int) -> Decimal:
        """Ціна з договору (як у специфікації), з урахуванням повідомлень про зміну ціни."""
        item = next(i for i in supplier.spec if i.product == product)
        price = item.price_v2 if version == 2 else item.price_v1
        for notice in supplier.price_notices:
            if notice.product == product and day >= notice.effective:
                price = notice.new_price
        if price is None:
            raise ValueError(f"{supplier.code}: товару {product} немає в договорі версії {version}")
        return price

    def invoice_price(self, supplier: Supplier, product: str, day: date, version: int) -> Decimal:
        """Ціна без ПДВ, яка має стояти в накладній."""
        price = self.contract_price(supplier, product, day, version)
        if supplier.vat_payer and supplier.terms(version).prices_include_vat:
            return without_vat(price, self.ds.product_rate(product))
        return price

    def build_invoice(
        self,
        supplier: Supplier,
        location: str,
        day: date,
        items: list[Item],
        version: int | None = None,
    ) -> Invoice:
        """Правильна накладна за договором: ціни, знижка, доставка, ПДВ."""
        version = version or self.version(supplier, day)
        terms = supplier.terms(version)
        lines: list[InvoiceLine] = []
        for it in items:
            unit = self.ds.product(it.product).unit
            price = it.price if it.price is not None else self.invoice_price(supplier, it.product, day, version)
            lines.append(
                InvoiceLine(
                    product=it.product,
                    name=it.name,
                    unit=unit,
                    qty=it.qty,
                    price=price,
                    amount=money(it.qty * price),
                    vat_rate=self.ds.product_rate(it.product),
                )
            )

        if terms.discount:
            group_lines = [ln for ln in lines if self.groups.get(ln.product or "") == terms.discount.group]
            if sum(ln.qty for ln in group_lines) >= terms.discount.min_units:
                base = sum(ln.amount for ln in group_lines)
                amount = -money(base * terms.discount.percent / 100)
                lines.append(
                    InvoiceLine(
                        product=None,
                        name=self.L.t("lines.discount", percent=self.L.qty(terms.discount.percent)),
                        unit="",
                        qty=Decimal(1),
                        price=amount,
                        amount=amount,
                        kind="discount",
                        vat_rate=self.ds.group_rate(terms.discount.group),
                    )
                )

        goods = sum(ln.amount for ln in lines)
        if terms.delivery_free_from is not None and goods < terms.delivery_free_from and terms.delivery_fee:
            lines.append(self.delivery_line(terms.delivery_fee))

        return self.with_totals(
            Invoice(
                number="",
                date=day,
                supplier=supplier.code,
                location=location,
                contract_version=version,
                lines=lines,
                subtotal=Decimal(0),
                vat=Decimal(0),
                total=Decimal(0),
                vat_shown=supplier.vat_payer,
            )
        )

    def delivery_line(self, fee: Decimal) -> InvoiceLine:
        return InvoiceLine(
            product=None,
            name=self.L.t("lines.delivery"),
            unit=self.L.t("lines.delivery_unit"),
            qty=Decimal(1),
            price=fee,
            amount=fee,
            kind="delivery",
            vat_rate=self.ds.company.vat_rate,  # послуга доставки — за основною ставкою
        )

    def with_totals(self, inv: Invoice) -> Invoice:
        """Підсумки рахуються за сумами рядків, як їх надрукував постачальник.

        ПДВ — окремо за кожною ставкою від суми рядків із цією ставкою (за однієї ставки — від усієї суми).
        """
        subtotal = sum((ln.amount for ln in inv.lines), Decimal(0))
        bases: dict[Decimal, Decimal] = {}
        for ln in inv.lines:
            bases[ln.vat_rate] = bases.get(ln.vat_rate, Decimal(0)) + ln.amount
        vat = sum((vat_of(b, r) for r, b in bases.items()), Decimal(0)) if inv.vat_shown else Decimal(0)
        return inv.model_copy(update={"subtotal": money(subtotal), "vat": vat, "total": money(subtotal + vat)})

    # ---------- поставки ----------

    def delivery_days(self, supplier: Supplier) -> list[date]:
        start, end = self.ds.company.period.start, self.ds.company.period.end
        first_monday = start - timedelta(days=start.weekday())
        days = []
        day = start
        while day <= end:
            week = (day - first_monday).days // 7
            sch = supplier.schedule
            if day.weekday() in sch.weekdays and (week + sch.week_offset) % sch.every_weeks == 0:
                days.append(day)
            day += timedelta(days=1)
        return days

    def random_items(self, supplier: Supplier, version: int) -> list[Item]:
        items = []
        available = [s for s in supplier.spec if (s.price_v2 if version == 2 else s.price_v1) is not None]
        for s in available:
            if self.rng.random() < s.p:
                lo, hi = s.qty
                qty = self.rng.randint(lo, hi)
                if hi >= 300:  # штучне пакування: кратно 50
                    qty = max(lo, round(qty / 50) * 50)
                items.append(Item(s.product, Decimal(qty), self.written_name(s.product, s.name)))
        if not items:
            s = available[0]
            items.append(Item(s.product, Decimal(s.qty[0]), s.name))
        return items

    def written_name(self, product: str, supplier_name: str) -> str:
        """Зазвичай постачальник пише по-своєму; іноді — іншим варіантом назви."""
        if self.rng.random() < 0.15:
            options = [self.ds.product(product).name, *self.ds.product(product).synonyms]
            return self.rng.choice(options)
        return supplier_name

    def ensure_min_order(self, supplier: Supplier, inv: Invoice, items: list[Item]) -> Invoice:
        terms = supplier.terms(inv.contract_version)
        while terms.min_order is not None and inv.subtotal < terms.min_order:
            items[0].qty += Decimal(supplier.spec[0].qty[0])
            inv = self.build_invoice(supplier, inv.location, inv.date, items)
        return inv

    # ---------- головний цикл ----------

    def run(self) -> Result:
        deliveries: list[tuple[Invoice, list[Item]]] = []
        for supplier in self.ds.suppliers:
            for day in self.delivery_days(supplier):
                version = self.version(supplier, day)
                for loc in self.ds.company.locations:
                    items = self.random_items(supplier, version)
                    inv = self.build_invoice(supplier, loc.code, day, items)
                    inv = self.ensure_min_order(supplier, inv, items)
                    deliveries.append((inv, items))

        deliveries.sort(key=lambda d: (d[0].date, d[0].supplier, d[0].location))
        counters: dict[str, int] = {}
        for i, (inv, items) in enumerate(deliveries):
            supplier = self.ds.supplier(inv.supplier)
            counters[inv.supplier] = counters.get(inv.supplier, 0) + 1
            seq = counters[inv.supplier]
            deliveries[i] = (
                inv.model_copy(
                    update={
                        "number": f"{supplier.doc_prefix}-{seq:05d}",
                        "file": f"invoices/{inv.date:%Y-%m}/{inv.supplier}-{seq:05d}.pdf",
                    }
                ),
                items,
            )

        result = Result(invoices=[d[0] for d in deliveries])
        planter = Planter(self, deliveries, result)
        for scenario in self.ds.scenarios:
            planter.plant(scenario)
        result.invoices.sort(key=lambda inv: (inv.date, inv.supplier, inv.location, inv.file))
        result.acts.sort(key=lambda a: a.date)
        for n, act in enumerate(result.acts, start=1):
            act.number = self.L.t("act.number", n=n)
            act.file = f"acts/act-{n:03d}.pdf"
        for d in result.discrepancies:
            if d.act_number == "pending":
                d.act_number = next(a.number for a in result.acts if a.invoice_number == d.invoice_number)
        return result


class Planter:
    """Закладає розбіжності за сценаріями й записує еталон."""

    def __init__(self, sim: Simulator, deliveries: list[tuple[Invoice, list[Item]]], result: Result):
        self.sim = sim
        self.L = sim.L
        self.cur = sim.ds.company.currency_symbol
        self.deliveries = deliveries
        self.result = result
        self.used: set[str] = set()

    def pick(self, sc: Scenario, location: str) -> tuple[Invoice, list[Item]]:
        for inv, items in self.deliveries:
            if (
                inv.supplier == sc.supplier
                and inv.location == location
                and sc.from_ <= inv.date <= sc.to
                and inv.number not in self.used
            ):
                self.used.add(inv.number)
                return inv, items
        raise ValueError(f"{sc.id}: немає поставки {sc.supplier}/{location} у вікні {sc.from_}..{sc.to}")

    def replace(self, old: Invoice, new: Invoice) -> None:
        idx = next(i for i, inv in enumerate(self.result.invoices) if inv.file == old.file)
        self.result.invoices[idx] = new

    def plant(self, sc: Scenario) -> None:
        for location in sc.locations:
            original, items = self.pick(sc, location)
            getattr(self, f"_{sc.kind}")(sc, original, [Item(i.product, i.qty, i.name, i.price) for i in items])

    # --- допоміжні ---

    def supplier(self, inv: Invoice) -> Supplier:
        return self.sim.ds.supplier(inv.supplier)

    def rebuild(self, inv: Invoice, items: list[Item], version: int | None = None) -> Invoice:
        new = self.sim.build_invoice(self.supplier(inv), inv.location, inv.date, items, version)
        return new.model_copy(update={"number": inv.number, "file": inv.file})

    def ensure_item(self, inv: Invoice, items: list[Item], product: str, qty: Decimal | None = None) -> list[Item]:
        found = next((i for i in items if i.product == product), None)
        spec = next((s for s in self.supplier(inv).spec if s.product == product), None)
        if found is None:
            found = Item(
                product,
                Decimal(spec.qty[0]) if spec else Decimal(1),
                spec.name if spec else product,
            )
            items.insert(0, found)
        if qty is not None:
            found.qty = qty
        return items

    def line_no(self, inv: Invoice, product: str) -> int:
        return next(n for n, ln in enumerate(inv.lines, start=1) if ln.product == product)

    def record(
        self,
        sc: Scenario,
        inv: Invoice,
        correct: Invoice,
        line: int | None,
        texts: tuple[str, str],
        overpayment: Decimal | None = None,
        act: bool = False,
    ) -> None:
        expected, actual = texts
        self.result.discrepancies.append(
            Discrepancy(
                id=f"{sc.id}-{inv.location}" if len(sc.locations) > 1 else sc.id,
                kind=sc.kind,
                title=sc.title,
                supplier=inv.supplier,
                location=inv.location,
                invoice_number=inv.number,
                invoice_file=inv.file,
                invoice_date=inv.date,
                line=line,
                act_number="pending" if act else None,
                expected=expected,
                actual=actual,
                overpayment=money(overpayment if overpayment is not None else inv.total - correct.total),
            )
        )

    def texts(self, kind: str, **values) -> tuple[str, str]:
        """Тексти «як має бути» / «як у документі» з мовного пакета."""
        expected, actual = self.L.raw(f"planted.{kind}")
        values.setdefault("cur", self.cur)
        return expected.format(**values), actual.format(**values)

    def add_act(self, inv: Invoice, lines: list[ActLine]) -> None:
        self.result.acts.append(
            Act(
                number="",
                date=inv.date,
                invoice_number=inv.number,
                supplier=inv.supplier,
                location=inv.location,
                lines=lines,
            )
        )

    # --- види розбіжностей ---

    def _price_above_contract(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        items = self.ensure_item(inv, items, sc.product)
        correct = self.rebuild(inv, items)
        n = self.line_no(correct, sc.product)
        contract = correct.lines[n - 1].price
        lines = [ln.model_copy() for ln in correct.lines]
        lines[n - 1] = lines[n - 1].model_copy(update={"price": sc.price, "amount": money(lines[n - 1].qty * sc.price)})
        bad = self.sim.with_totals(correct.model_copy(update={"lines": lines}))
        bad = self._recalc_discount(bad)
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(sc.kind, contract=self.L.money(contract), price=self.L.money(sc.price)),
        )

    def _recalc_discount(self, inv: Invoice) -> Invoice:
        """Якщо в накладній є знижка, постачальник рахує її від надрукованих сум."""
        terms = self.sim.ds.supplier(inv.supplier).terms(inv.contract_version)
        if not terms.discount or not any(ln.kind == "discount" for ln in inv.lines):
            return inv
        base = sum(ln.amount for ln in inv.lines if self.sim.groups.get(ln.product or "") == terms.discount.group)
        amount = -money(base * terms.discount.percent / 100)
        lines = [
            ln.model_copy(update={"price": amount, "amount": amount}) if ln.kind == "discount" else ln
            for ln in inv.lines
        ]
        return self.sim.with_totals(inv.model_copy(update={"lines": lines}))

    def _double_vat(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        supplier = self.supplier(inv)
        correct = self.rebuild(inv, items)
        lines = []
        for ln in correct.lines:
            if ln.kind == "goods":
                price = self.sim.contract_price(supplier, ln.product, inv.date, inv.contract_version)
                ln = ln.model_copy(update={"price": price, "amount": money(ln.qty * price)})
            lines.append(ln)
        bad = self.sim.with_totals(correct.model_copy(update={"lines": lines}))
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            None,
            self.texts(sc.kind, correct=self.L.money(correct.total), total=self.L.money(bad.total)),
        )

    def _vat_non_payer(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        correct = self.rebuild(inv, items)
        bad = self.sim.with_totals(correct.model_copy(update={"vat_shown": True}))
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            None,
            self.texts(sc.kind, zero=self.L.money(Decimal(0)), vat=self.L.money(bad.vat)),
        )

    def _price_early(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        supplier = self.supplier(inv)
        correct = self.rebuild(inv, items)
        # Постачальник узяв ціни редакції 2, решта умов лишилася від редакції 1
        early = [
            Item(i.product, i.qty, i.name, self.sim.invoice_price(supplier, i.product, inv.date, 2)) for i in items
        ]
        bad = self.rebuild(inv, early)
        changed = [
            n for n, (a, b) in enumerate(zip(correct.lines, bad.lines, strict=False), start=1) if a.price != b.price
        ]
        self.replace(inv, bad)
        n = changed[0] if changed else None
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(sc.kind, date=self.L.short_date(self.supplier(inv).contract.effective_v2)),
        )

    def _discount_missing(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        terms = self.supplier(inv).terms(inv.contract_version)
        group_qty = sum(i.qty for i in items if self.sim.groups[i.product] == terms.discount.group)
        if group_qty < terms.discount.min_units:
            items = self.ensure_item(inv, items, sc.product)
            extra = next(i for i in items if i.product == sc.product)
            extra.qty += Decimal(terms.discount.min_units) - group_qty
        correct = self.rebuild(inv, items)
        discount = next(ln for ln in correct.lines if ln.kind == "discount")
        bad = self.sim.with_totals(
            correct.model_copy(update={"lines": [ln for ln in correct.lines if ln.kind != "discount"]})
        )
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            None,
            self.texts(sc.kind, amount=self.L.money(-discount.amount)),
        )

    def _arithmetic_error(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        items = self.ensure_item(inv, items, sc.product)
        correct = self.rebuild(inv, items)
        n = self.line_no(correct, sc.product)
        lines = [ln.model_copy() for ln in correct.lines]
        right = lines[n - 1].amount
        lines[n - 1] = lines[n - 1].model_copy(update={"amount": right + sc.delta})
        bad = self.sim.with_totals(correct.model_copy(update={"lines": lines}))
        self.replace(inv, bad)
        ln = bad.lines[n - 1]
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(
                sc.kind,
                qty=self.L.qty(ln.qty),
                price=self.L.money(ln.price),
                right=self.L.money(right),
                amount=self.L.money(ln.amount),
            ),
        )

    def _non_contract_item(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        correct = self.rebuild(inv, items)
        bad = self.rebuild(inv, [*items, Item(sc.product, sc.qty, sc.name, sc.price)])
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            self.line_no(bad, sc.product),
            self.texts(sc.kind, name=sc.name, qty=self.L.qty(sc.qty), price=self.L.money(sc.price)),
        )

    def _delivery_fee_wrong(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        terms = self.supplier(inv).terms(inv.contract_version)
        correct = self.rebuild(inv, items)
        # Доповнюємо поставку, доки за договором доставка не стане безкоштовною.
        # Порівнюємо не subtotal (він уже містить доставку), а наявність рядка доставки
        while any(ln.kind == "delivery" for ln in correct.lines):
            items[0].qty += 1
            correct = self.rebuild(inv, items)
        bad = self.sim.with_totals(
            correct.model_copy(update={"lines": [*correct.lines, self.sim.delivery_line(terms.delivery_fee)]})
        )
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            len(bad.lines),
            self.texts(
                sc.kind,
                free_from=self.L.money(terms.delivery_free_from),
                subtotal=self.L.money(correct.subtotal),
                fee=self.L.money(terms.delivery_fee),
            ),
        )

    def _duplicate(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        copy = inv.model_copy(update={"file": inv.file.replace(".pdf", "-copy.pdf"), "duplicate_of": inv.file})
        self.result.invoices.append(copy)
        self.record(
            sc,
            copy,
            copy,
            None,
            self.texts(sc.kind, number=inv.number, file=inv.file),
            overpayment=copy.total,
        )

    def _short_delivery(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        items = self.ensure_item(inv, items, sc.product, sc.invoiced_qty)
        bad = self.rebuild(inv, items)
        delivered = [
            Item(i.product, sc.actual_qty if i.product == sc.product else i.qty, i.name, i.price) for i in items
        ]
        correct = self.rebuild(inv, delivered)
        self.replace(inv, bad)
        n = self.line_no(bad, sc.product)
        unit = bad.lines[n - 1].unit
        self.add_act(
            bad,
            [
                ActLine(
                    name=bad.lines[n - 1].name,
                    unit=unit,
                    invoiced_qty=sc.invoiced_qty,
                    actual_qty=sc.actual_qty,
                    note=self.L.t("act.notes.short"),
                )
            ],
        )
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(sc.kind, actual=self.L.qty(sc.actual_qty), invoiced=self.L.qty(sc.invoiced_qty), unit=unit),
            act=True,
        )

    def _wrong_item(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        items = self.ensure_item(inv, items, sc.product, sc.qty)
        bad = self.rebuild(inv, items)
        actual = self.sim.ds.product(sc.actual_product)
        spec_name = next(s.name for s in self.supplier(inv).spec if s.product == sc.actual_product)
        delivered = [Item(sc.actual_product, i.qty, spec_name) if i.product == sc.product else i for i in items]
        correct = self.rebuild(inv, delivered)
        self.replace(inv, bad)
        n = self.line_no(bad, sc.product)
        self.add_act(
            bad,
            [
                ActLine(
                    name=bad.lines[n - 1].name,
                    unit=actual.unit,
                    invoiced_qty=sc.qty,
                    actual_qty=Decimal(0),
                    note=self.L.t("act.notes.missing"),
                ),
                ActLine(
                    name=actual.name,
                    unit=actual.unit,
                    invoiced_qty=Decimal(0),
                    actual_qty=sc.qty,
                    note=self.L.t("act.notes.substituted"),
                ),
            ],
        )
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(sc.kind, actual=actual.name, written=bad.lines[n - 1].name),
            act=True,
        )

    def _not_ordered(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        correct = self.rebuild(inv, items)
        bad = self.rebuild(inv, [*items, Item(sc.product, sc.qty, sc.name, sc.price)])
        self.replace(inv, bad)
        n = self.line_no(bad, sc.product)
        self.add_act(
            bad,
            [
                ActLine(
                    name=sc.name,
                    unit=bad.lines[n - 1].unit,
                    invoiced_qty=sc.qty,
                    actual_qty=Decimal(0),
                    note=self.L.t("act.notes.not_ordered"),
                )
            ],
        )
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(sc.kind, name=sc.name),
            act=True,
        )

    def _vat_rate_wrong(self, sc: Scenario, inv: Invoice, items: list[Item]) -> None:
        """У рядку надруковано чужу ставку ПДВ (наприклад, 23% замість 0% на масло)."""
        items = self.ensure_item(inv, items, sc.product)
        correct = self.rebuild(inv, items)
        n = self.line_no(correct, sc.product)
        lines = [ln.model_copy() for ln in correct.lines]
        expected = lines[n - 1].vat_rate
        lines[n - 1] = lines[n - 1].model_copy(update={"vat_rate": sc.rate})
        bad = self.sim.with_totals(correct.model_copy(update={"lines": lines}))
        self.replace(inv, bad)
        self.record(
            sc,
            bad,
            correct,
            n,
            self.texts(
                sc.kind,
                expected=self.L.rate(expected),
                product=self.sim.ds.product(sc.product).name,
                rate=self.L.rate(sc.rate),
            ),
        )
