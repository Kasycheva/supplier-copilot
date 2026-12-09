"""Сверка каждой накладной с договором, письмами об изменении цен и актами приёмки.

Идея та же, что в генераторе, только наоборот: по договору и акту строим «правильную» накладную —
договорные цены (с приведением ПДВ), фактически принятое количество, скидка и доставка по условиям,
правильная арифметика и ПДВ. Переплата = итог накладной − итог правильной накладной.
Отдельно называем, ЧТО именно не так: цена выше договорной, двойной ПДВ, недовоз…

Всё считается кодом в Decimal. Модель здесь не участвует.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import psycopg
from pydantic import BaseModel

from supplier_copilot.contracts.terms import ContractTerms, extract_terms
from supplier_copilot.datagen.money import fmt_money, fmt_qty, money, vat_of, without_vat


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
    prices: dict[int, Decimal]  # product_id → цена как в спецификации


@dataclass
class Line:
    line_no: int
    kind: str
    written_name: str
    product_id: int | None
    qty: Decimal
    price: Decimal
    amount: Decimal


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
    group_of: dict[int, str]  # product_id → название группы
    product_name: dict[int, str]


# ---------- загрузка (несколько запросов на все данные) ----------


def refresh_terms(conn: psycopg.Connection) -> int:
    """Пересчитывает условия (terms) всех договоров из их пунктов."""
    ids = [r[0] for r in conn.execute("SELECT id FROM core.contracts")]
    for cid in ids:
        clauses = [
            {"clause_no": n, "body": b}
            for n, b in conn.execute("SELECT clause_no, body FROM core.contract_clauses WHERE contract_id = %s", (cid,))
        ]
        conn.execute(
            "UPDATE core.contracts SET terms = %s WHERE id = %s", (extract_terms(clauses).model_dump_json(), cid)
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
    for iid, no, kind, name, pid, qty, price, amount in conn.execute(
        "SELECT l.invoice_id, l.line_no, l.kind, l.written_name, l.product_id, l.qty, l.price, l.amount"
        " FROM core.invoice_lines l JOIN core.invoices i ON i.id = l.invoice_id"
        " WHERE i.status = 'confirmed' ORDER BY l.invoice_id, l.line_no"
    ):
        invoices[iid].lines.append(Line(no, kind, name, pid, qty, price, amount))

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
    group_of, product_name = {}, {}
    for pid, name, group in conn.execute(
        "SELECT p.id, p.name, g.name FROM core.products p JOIN core.product_groups g ON g.id = p.group_id"
    ):
        group_of[pid], product_name[pid] = group, name
    return Data(list(invoices.values()), contracts, notices, acts, group_of, product_name)


# ---------- сверка ----------


class Reconciler:
    def __init__(self, data: Data, vat_rate: Decimal):
        self.d = data
        self.rate = vat_rate

    def contract_price(self, contract: Contract, product_id: int, on: date) -> Decimal | None:
        """Цена без ПДВ, которая должна стоять в накладной на эту дату."""
        price = contract.prices.get(product_id)
        if price is None:
            return None
        for sid, pid, notice_date, eff, new_price in self.d.notices:  # письмо об изменении цены по договору
            if (
                sid == contract.supplier_id
                and pid == product_id
                and eff <= on
                and notice_date >= contract.effective_from
            ):
                price = new_price
        return without_vat(price, self.rate) if contract.prices_include_vat else price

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
            if key in seen:  # та же накладная второй раз — к оплате вся сумма
                findings.append(
                    Finding(
                        kind="duplicate",
                        invoice_id=inv.id,
                        expected=f"накладна {inv.number} вже отримана раніше",
                        actual="та сама накладна надійшла вдруге",
                        overpayment=inv.total,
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

        def add(
            kind: str,
            line_no: int | None,
            expected: str,
            actual: str,
            clause: str | None = None,
            act_id: int | None = None,
        ) -> None:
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

        # Двойной ПДВ: договор «з ПДВ», а в накладной договорная цена стоит как цена без ПДВ
        goods = [ln for ln in inv.lines if ln.kind == "goods"]
        raw = [(ln, contract.prices.get(ln.product_id)) for ln in goods if ln.product_id in contract.prices]
        double_vat = inv.vat_payer and contract.prices_include_vat and raw and all(ln.price == p for ln, p in raw)
        if double_vat:
            add(
                "double_vat", None, "ціни договору вже з ПДВ", "ПДВ нараховано зверху договірної ціни", terms.vat_clause
            )
        nxt = self.next_version(contract)

        correct: list[tuple[int, Decimal, Decimal]] = []  # (product_id, qty, цена без ПДВ)
        for ln in goods:
            if ln.amount != money(ln.qty * ln.price):
                add(
                    "arithmetic_error",
                    ln.line_no,
                    f"{fmt_qty(ln.qty)} × {fmt_money(ln.price)} = {fmt_money(money(ln.qty * ln.price))}",
                    f"у рядку {fmt_money(ln.amount)}",
                )
            act_line = next((a for a in acts if a[1] == ln.written_name and a[3] > 0), None)
            price = self.contract_price(contract, ln.product_id, inv.invoice_date) if ln.product_id else None

            if act_line and act_line[4] == 0:  # по акту не принято
                replacement = next((a for a in acts if a[3] == 0 and a[4] > 0), None)
                if replacement:
                    new_price = self.contract_price(contract, replacement[2], inv.invoice_date)
                    add(
                        "wrong_item",
                        ln.line_no,
                        f"фактично привезено: {replacement[1]}",
                        f"у накладній: {ln.written_name}",
                        act_id=act_line[0],
                    )
                    correct.append((replacement[2], replacement[4], new_price))
                else:
                    add(
                        "not_ordered",
                        ln.line_no,
                        "товар не замовлявся, повернуто водію (акт)",
                        f"залишився в накладній: {ln.written_name}",
                        act_id=act_line[0],
                    )
                continue
            if price is None:
                add(
                    "non_contract_item",
                    ln.line_no,
                    "товару немає в специфікації договору",
                    f"{ln.written_name}: {fmt_qty(ln.qty)} × {fmt_money(ln.price)}",
                    "Додаток 1",
                )
                continue
            qty = ln.qty
            if act_line and act_line[4] < act_line[3]:
                qty = act_line[4]
                add(
                    "short_delivery",
                    ln.line_no,
                    f"фактично прийнято {fmt_qty(act_line[4])}",
                    f"у накладній {fmt_qty(act_line[3])}",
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
                        f"до {nxt.effective_from:%d.%m.%Y} діє ціна {fmt_money(price)} без ПДВ",
                        f"ціна {fmt_money(ln.price)} (з наступної редакції)",
                        "Додаток 1",
                    )
                elif ln.price > price:
                    add(
                        "price_above_contract",
                        ln.line_no,
                        f"ціна {fmt_money(price)} без ПДВ (договір)",
                        f"ціна {fmt_money(ln.price)}",
                        "Додаток 1",
                    )
            correct.append((ln.product_id, qty, price))

        # Правильная накладная: суммы, скидка, доставка, ПДВ — по условиям договора
        amounts = [(pid, money(q * p)) for pid, q, p in correct]
        subtotal = sum((a for _, a in amounts), Decimal(0))
        disc = terms.discount
        if disc:
            group = [(pid, q) for pid, q, _ in correct if self.d.group_of.get(pid) == disc.group_name]
            if sum((q for _, q in group), Decimal(0)) >= disc.min_units:
                base = sum((a for pid, a in amounts if self.d.group_of.get(pid) == disc.group_name), Decimal(0))
                discount = money(base * disc.percent / 100)
                subtotal -= discount
                if not any(ln.kind == "discount" for ln in inv.lines):
                    add(
                        "discount_missing",
                        None,
                        f"знижка {fmt_qty(disc.percent)}% = {fmt_money(discount)} без ПДВ",
                        "знижки немає",
                        disc.clause_no,
                    )
        fee_expected = (
            not terms.delivery_always_free
            and terms.delivery_free_from is not None
            and subtotal < terms.delivery_free_from
        )
        if fee_expected and terms.delivery_fee:
            subtotal += terms.delivery_fee
        delivery_line = next((ln for ln in inv.lines if ln.kind == "delivery"), None)
        if delivery_line and not fee_expected:
            free = (
                "доставка за рахунок постачальника"
                if terms.delivery_always_free
                else f"доставка безкоштовна від {fmt_money(terms.delivery_free_from)} без ПДВ"
            )
            add(
                "delivery_fee_wrong",
                delivery_line.line_no,
                free,
                f"виставлено доставку {fmt_money(delivery_line.amount)}",
                terms.delivery_clause,
            )
        if not inv.vat_payer and inv.vat > 0:
            add(
                "vat_non_payer",
                None,
                "постачальник не є платником ПДВ",
                f"нараховано ПДВ {fmt_money(inv.vat)}",
                terms.vat_clause,
            )

        correct_total = subtotal + (vat_of(subtotal, self.rate) if inv.vat_payer else Decimal(0))
        overpay = money(inv.total - correct_total)
        if found:
            found[0].overpayment = overpay  # одна сумма на накладную; при нескольких причинах — на первую
        elif overpay != 0:  # сумма не сходится, а понятной причины нет — честно показываем
            add(
                "unexplained",
                None,
                f"за договором до сплати {fmt_money(correct_total)}",
                f"у накладній {fmt_money(inv.total)}",
            )
            found[0].overpayment = overpay
        return found


def reconcile(conn: psycopg.Connection, vat_rate: Decimal) -> list[Finding]:
    """Пересчитывает все расхождения и сохраняет их в core.findings."""
    findings = Reconciler(load_data(conn), vat_rate).run()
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
