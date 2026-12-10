"""Звірка кожної накладної з договором, листами про зміну цін і актами приймання.

Ідея та сама, що в генераторі, лише навпаки: за договором і актом будуємо «правильну» накладну —
договірні ціни (з приведенням ПДВ), фактично прийняту кількість, знижку й доставку за умовами,
правильну арифметику та ПДВ. Переплата = підсумок накладної − підсумок правильної накладної.
Окремо називаємо, ЩО саме не так: ціна вища за договірну, подвійний ПДВ, недовіз…

Усе рахується кодом у Decimal. Модель тут не бере участі.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import psycopg
from pydantic import BaseModel

from supplier_copilot.contracts.terms import ContractTerms, extract_terms
from supplier_copilot.datagen.money import money, vat_of, without_vat
from supplier_copilot.lang import Lang
from supplier_copilot.scope import Scope


class Finding(BaseModel):
    kind: str
    invoice_id: int
    line_no: int | None = None
    act_id: int | None = None
    contract_id: int | None = None
    clause_no: str | None = None
    expected: str
    actual: str
    overpayment: Decimal = Decimal("0.00")


@dataclass
class Contract:
    id: int
    supplier_id: int
    effective_from: date
    effective_to: date | None
    prices_include_vat: bool
    terms: ContractTerms
    prices: dict[int, Decimal]  # product_id → ціна як у специфікації


@dataclass
class Line:
    line_no: int
    kind: str
    written_name: str
    product_id: int | None
    qty: Decimal
    price: Decimal
    amount: Decimal
    vat_rate: Decimal | None  # як надруковано в накладній (або ставка товару, якщо колонки ставки немає)


@dataclass
class Invoice:
    id: int
    number: str
    invoice_date: date
    supplier_id: int
    vat_payer: bool
    contract_id: int | None
    subtotal: Decimal
    vat: Decimal
    total: Decimal
    lines: list[Line] = field(default_factory=list)


@dataclass
class Data:
    invoices: list[Invoice]
    contracts: dict[int, Contract]
    notices: list[tuple[int, int, date, date, Decimal]]  # supplier, product, notice_date, effective_from, price
    acts: dict[int, list[tuple]]  # invoice_id → [(act_id, written_name, product_id, invoiced, actual)]
    group_of: dict[int, str]  # product_id → назва групи
    product_name: dict[int, str]
    rate_of: dict[int, Decimal | None]  # product_id → ставка ПДВ товару


# ---------- завантаження (кілька запитів на всі дані) ----------


def refresh_terms(conn: psycopg.Connection, L: Lang) -> int:
    """Перераховує умови (terms) усіх договорів з їхніх пунктів."""
    ids = [r[0] for r in conn.execute("SELECT id FROM core.contracts")]
    for cid in ids:
        clauses = [
            {"clause_no": n, "body": b}
            for n, b in conn.execute("SELECT clause_no, body FROM core.contract_clauses WHERE contract_id = %s", (cid,))
        ]
        conn.execute(
            "UPDATE core.contracts SET terms = %s WHERE id = %s", (extract_terms(clauses, L).model_dump_json(), cid)
        )
    return len(ids)


def load_data(conn: psycopg.Connection) -> Data:
    contracts: dict[int, Contract] = {}
    for cid, sid, ef, et, incl, terms in conn.execute(
        "SELECT id, supplier_id, effective_from, effective_to, prices_include_vat, terms FROM core.contracts"
    ):
        contracts[cid] = Contract(cid, sid, ef, et, incl, ContractTerms.model_validate(terms or {}), {})
    for cid, pid, price in conn.execute("SELECT contract_id, product_id, price FROM core.contract_prices"):
        contracts[cid].prices[pid] = price

    invoices: dict[int, Invoice] = {}
    for row in conn.execute(
        "SELECT i.id, i.number, i.invoice_date, i.supplier_id, s.vat_payer, i.contract_id, i.subtotal, i.vat, i.total"
        " FROM core.invoices i JOIN core.suppliers s ON s.id = i.supplier_id WHERE i.status = 'confirmed'"
        " ORDER BY i.id"
    ):
        invoices[row[0]] = Invoice(*row)
    for iid, no, kind, name, pid, qty, price, amount, rate in conn.execute(
        "SELECT l.invoice_id, l.line_no, l.kind, l.written_name, l.product_id, l.qty, l.price, l.amount, l.vat_rate"
        " FROM core.invoice_lines l JOIN core.invoices i ON i.id = l.invoice_id"
        " WHERE i.status = 'confirmed' ORDER BY l.invoice_id, l.line_no"
    ):
        invoices[iid].lines.append(Line(no, kind, name, pid, qty, price, amount, rate))

    acts: dict[int, list[tuple]] = {}
    for iid, aid, name, pid, inv_q, act_q in conn.execute(
        "SELECT a.invoice_id, a.id, al.written_name, al.product_id, al.invoiced_qty, al.actual_qty"
        " FROM core.act_lines al JOIN core.acts a ON a.id = al.act_id WHERE a.invoice_id IS NOT NULL"
        " ORDER BY al.line_no"
    ):
        acts.setdefault(iid, []).append((aid, name, pid, inv_q, act_q))

    notices = list(
        conn.execute("SELECT supplier_id, product_id, notice_date, effective_from, new_price FROM core.price_notices")
    )
    group_of, product_name, rate_of = {}, {}, {}
    for pid, name, group, rate in conn.execute(
        "SELECT p.id, p.name, g.name, p.vat_rate FROM core.products p JOIN core.product_groups g ON g.id = p.group_id"
    ):
        group_of[pid], product_name[pid], rate_of[pid] = group, name, rate
    return Data(list(invoices.values()), contracts, notices, acts, group_of, product_name, rate_of)


# ---------- звірка ----------


class Reconciler:
    def __init__(self, data: Data, scope: Scope):
        self.d = data
        self.L = scope.lang
        self.standard = scope.company.vat_rate  # основна ставка: доставка, товари без своєї ставки

    def rate(self, product_id: int | None) -> Decimal:
        rate = self.d.rate_of.get(product_id) if product_id else None
        return rate if rate is not None else self.standard

    def group_rate(self, group_name: str) -> Decimal:
        """Ставка групи (для рядка знижки) — ставка її товарів."""
        rates = {self.rate(pid) for pid, g in self.d.group_of.items() if g == group_name}
        return rates.pop() if len(rates) == 1 else self.standard

    def texts(self, kind: str, **values) -> tuple[str, str]:
        expected, actual = self.L.raw(f"findings.{kind}")
        return expected.format(**values), actual.format(**values)

    def contract_price(self, contract: Contract, product_id: int, on: date) -> Decimal | None:
        """Ціна без ПДВ, яка має стояти в накладній на цю дату."""
        price = contract.prices.get(product_id)
        if price is None:
            return None
        for sid, pid, notice_date, eff, new_price in self.d.notices:  # лист про зміну ціни за договором
            if (
                sid == contract.supplier_id
                and pid == product_id
                and eff <= on
                and notice_date >= contract.effective_from
            ):
                price = new_price
        return without_vat(price, self.rate(product_id)) if contract.prices_include_vat else price

    def next_version(self, contract: Contract) -> Contract | None:
        later = [
            c
            for c in self.d.contracts.values()
            if c.supplier_id == contract.supplier_id and c.effective_from > contract.effective_from
        ]
        return min(later, key=lambda c: c.effective_from, default=None)

    def run(self) -> list[Finding]:
        findings: list[Finding] = []
        seen: dict[tuple[int, str], int] = {}
        for inv in self.d.invoices:
            key = (inv.supplier_id, inv.number)
            if key in seen:  # та сама накладна вдруге — до оплати вся сума
                expected, actual = self.texts("duplicate", number=inv.number)
                findings.append(
                    Finding(
                        kind="duplicate", invoice_id=inv.id, expected=expected, actual=actual, overpayment=inv.total
                    )
                )
                continue
            seen[key] = inv.id
            findings += self.check_invoice(inv)
        return findings

    def check_invoice(self, inv: Invoice) -> list[Finding]:
        contract = self.d.contracts.get(inv.contract_id) if inv.contract_id else None
        if contract is None:
            return []
        terms = contract.terms
        found: list[Finding] = []
        acts = self.d.acts.get(inv.id, [])

        L = self.L
        annex = L.t("contract.annex")

        def add(
            kind: str,
            line_no: int | None,
            texts: tuple[str, str],
            clause: str | None = None,
            act_id: int | None = None,
        ) -> None:
            expected, actual = texts
            found.append(
                Finding(
                    kind=kind,
                    invoice_id=inv.id,
                    line_no=line_no,
                    act_id=act_id,
                    contract_id=contract.id,
                    clause_no=clause,
                    expected=expected,
                    actual=actual,
                )
            )

        # Подвійний ПДВ: договір «з ПДВ», а в накладній договірна ціна стоїть як ціна без ПДВ
        goods = [ln for ln in inv.lines if ln.kind == "goods"]
        raw = [(ln, contract.prices.get(ln.product_id)) for ln in goods if ln.product_id in contract.prices]
        double_vat = inv.vat_payer and contract.prices_include_vat and raw and all(ln.price == p for ln, p in raw)
        if double_vat:
            add("double_vat", None, self.texts("double_vat"), terms.vat_clause)
        nxt = self.next_version(contract)

        correct: list[tuple[int, Decimal, Decimal]] = []  # (product_id, qty, ціна без ПДВ)
        for ln in goods:
            if ln.amount != money(ln.qty * ln.price):
                add(
                    "arithmetic_error",
                    ln.line_no,
                    self.texts(
                        "arithmetic_error",
                        qty=L.qty(ln.qty),
                        price=L.money(ln.price),
                        right=L.money(money(ln.qty * ln.price)),
                        amount=L.money(ln.amount),
                    ),
                )
            if ln.product_id and ln.vat_rate is not None and ln.vat_rate != self.rate(ln.product_id):
                add(
                    "vat_rate_wrong",
                    ln.line_no,
                    self.texts(
                        "vat_rate_wrong",
                        expected=L.rate(self.rate(ln.product_id)),
                        product=self.d.product_name[ln.product_id],
                        rate=L.rate(ln.vat_rate),
                    ),
                )
            act_line = next((a for a in acts if a[1] == ln.written_name and a[3] > 0), None)
            price = self.contract_price(contract, ln.product_id, inv.invoice_date) if ln.product_id else None

            if act_line and act_line[4] == 0:  # за актом не прийнято
                replacement = next((a for a in acts if a[3] == 0 and a[4] > 0), None)
                if replacement:
                    new_price = self.contract_price(contract, replacement[2], inv.invoice_date)
                    add(
                        "wrong_item",
                        ln.line_no,
                        self.texts("wrong_item", actual=replacement[1], written=ln.written_name),
                        act_id=act_line[0],
                    )
                    correct.append((replacement[2], replacement[4], new_price))
                else:
                    add("not_ordered", ln.line_no, self.texts("not_ordered", name=ln.written_name), act_id=act_line[0])
                continue
            if price is None:
                add(
                    "non_contract_item",
                    ln.line_no,
                    self.texts("non_contract_item", name=ln.written_name, qty=L.qty(ln.qty), price=L.money(ln.price)),
                    annex,
                )
                continue
            qty = ln.qty
            if act_line and act_line[4] < act_line[3]:
                qty = act_line[4]
                add(
                    "short_delivery",
                    ln.line_no,
                    self.texts("short_delivery", actual=L.qty(act_line[4]), invoiced=L.qty(act_line[3])),
                    act_id=act_line[0],
                )
            if ln.price != price and not double_vat:
                early = (
                    nxt
                    and inv.invoice_date < nxt.effective_from
                    and ln.price == self.contract_price(nxt, ln.product_id, nxt.effective_from)
                )
                if early:
                    add(
                        "price_early",
                        ln.line_no,
                        self.texts(
                            "price_early",
                            date=L.short_date(nxt.effective_from),
                            contract=L.money(price),
                            price=L.money(ln.price),
                        ),
                        annex,
                    )
                elif ln.price > price:
                    add(
                        "price_above_contract",
                        ln.line_no,
                        self.texts("price_above_contract", contract=L.money(price), price=L.money(ln.price)),
                        annex,
                    )
            correct.append((ln.product_id, qty, price))

        # Правильна накладна: суми, знижка, доставка, ПДВ — за умовами договору.
        # ПДВ — окремо за кожною ставкою (bases: ставка → сума без ПДВ)
        amounts = [(pid, money(q * p)) for pid, q, p in correct]
        subtotal = sum((a for _, a in amounts), Decimal(0))
        bases: dict[Decimal, Decimal] = {}
        for pid, a in amounts:
            bases[self.rate(pid)] = bases.get(self.rate(pid), Decimal(0)) + a
        disc = terms.discount
        if disc:
            group = [(pid, q) for pid, q, _ in correct if self.d.group_of.get(pid) == disc.group_name]
            if sum((q for _, q in group), Decimal(0)) >= disc.min_units:
                base = sum((a for pid, a in amounts if self.d.group_of.get(pid) == disc.group_name), Decimal(0))
                discount = money(base * disc.percent / 100)
                subtotal -= discount
                group_rate = self.group_rate(disc.group_name)
                bases[group_rate] = bases.get(group_rate, Decimal(0)) - discount
                if not any(ln.kind == "discount" for ln in inv.lines):
                    add(
                        "discount_missing",
                        None,
                        self.texts("discount_missing", percent=L.qty(disc.percent), amount=L.money(discount)),
                        disc.clause_no,
                    )
        fee_expected = (
            not terms.delivery_always_free
            and terms.delivery_free_from is not None
            and subtotal < terms.delivery_free_from
        )
        if fee_expected and terms.delivery_fee:
            subtotal += terms.delivery_fee
            bases[self.standard] = bases.get(self.standard, Decimal(0)) + terms.delivery_fee
        delivery_line = next((ln for ln in inv.lines if ln.kind == "delivery"), None)
        if delivery_line and not fee_expected:
            free = (
                L.t("findings.delivery_always_free")
                if terms.delivery_always_free
                else L.t("findings.delivery_free_from", amount=L.money(terms.delivery_free_from))
            )
            charged = L.t("findings.delivery_fee_wrong", amount=L.money(delivery_line.amount))
            add("delivery_fee_wrong", delivery_line.line_no, (free, charged), terms.delivery_clause)
        if not inv.vat_payer and inv.vat > 0:
            add("vat_non_payer", None, self.texts("vat_non_payer", vat=L.money(inv.vat)), terms.vat_clause)

        vat = sum((vat_of(b, r) for r, b in bases.items()), Decimal(0)) if inv.vat_payer else Decimal(0)
        correct_total = subtotal + vat
        overpay = money(inv.total - correct_total)
        if found:
            found[0].overpayment = overpay  # одна сума на накладну; за кількох причин — на першу
        elif overpay != 0:  # сума не сходиться, а зрозумілої причини немає — чесно показуємо
            add(
                "unexplained",
                None,
                self.texts("unexplained", correct=L.money(correct_total), total=L.money(inv.total)),
            )
            found[0].overpayment = overpay
        return found


def reconcile(conn: psycopg.Connection, scope: Scope) -> list[Finding]:
    """Перераховує всі розбіжності й зберігає їх у core.findings."""
    findings = Reconciler(load_data(conn), scope).run()
    with conn.transaction():
        conn.execute("DELETE FROM core.findings")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO core.findings (kind, invoice_id, line_no, act_id, contract_id, clause_no, expected,"
                " actual, overpayment) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (
                        f.kind,
                        f.invoice_id,
                        f.line_no,
                        f.act_id,
                        f.contract_id,
                        f.clause_no,
                        f.expected,
                        f.actual,
                        f.overpayment,
                    )
                    for f in findings
                ],
            )
    return findings
