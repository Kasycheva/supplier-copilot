"""Звірка та аналітика з командного рядка.

uv run python -X utf8 -m supplier_copilot.analytics reconcile ua   # перерахувати розбіжності
uv run python -X utf8 -m supplier_copilot.analytics eval ua        # порівняти з еталоном
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from decimal import Decimal

from supplier_copilot.analytics.reconcile import reconcile, refresh_terms
from supplier_copilot.config import DATA_ROOT, Settings
from supplier_copilot.scope import Scope


def run_reconcile(scope: Scope) -> list:
    L = scope.lang
    with scope.connect(autocommit=True) as conn:
        contracts = refresh_terms(conn, L)
        findings = reconcile(conn, scope)
    total = sum((f.overpayment for f in findings), Decimal(0))
    print(f"умови договорів оновлено: {contracts}")
    print(f"розбіжностей: {len(findings)}, під питанням: {L.cur(total, scope.company.currency_symbol)} з ПДВ")
    for kind, n in Counter(f.kind for f in findings).most_common():
        print(f"  {kind}: {n}")
    return findings


def evaluate(scope: Scope) -> None:
    L = scope.lang
    run_reconcile(scope)
    path = DATA_ROOT / scope.dataset / "generated" / "expected" / "discrepancies.json"
    expected = json.loads(path.read_text("utf-8"))
    with scope.connect() as conn:
        ours = conn.execute(
            "SELECT f.kind, s.code, i.number, f.overpayment FROM core.findings f"
            " JOIN core.invoices i ON i.id = f.invoice_id JOIN core.suppliers s ON s.id = i.supplier_id"
        ).fetchall()
    # Одна розбіжність може займати кілька рядків накладної (переплата на першому): згортаємо за накладною
    cases: dict[tuple[str, str, str], Decimal] = {}
    for kind, supplier, number, amount in ours:
        key = (kind, supplier, number)
        cases[key] = cases.get(key, Decimal(0)) + amount
    remaining = dict(cases)
    found = exact = 0
    for e in expected:
        key = (e["kind"], e["supplier"], e["invoice_number"])
        if key not in remaining:
            print(f"  не знайдено: {e['id']} {e['kind']} {e['invoice_number']} ({e['overpayment']})")
            continue
        amount = remaining.pop(key)
        found += 1
        if amount == Decimal(e["overpayment"]):
            exact += 1
        else:
            print(f"  сума не збігається: {e['id']} {e['kind']}: еталон {e['overpayment']}, у нас {amount}")
    extra = [(k, v) for k, v in remaining.items() if v != 0 or k[0] != "arithmetic_error"]
    for (kind, supplier, number), amount in extra:
        print(f"  зайве: {kind} {supplier} {number} {amount}")
    total_expected = sum(Decimal(e["overpayment"]) for e in expected)
    total_ours = sum(cases.values())
    print(f"\nзнайдено {found}/{len(expected)}, сума збіглася {exact}/{found}, зайвих {len(extra)}")
    print(f"під питанням: еталон {L.money(total_expected)}, у нас {L.money(total_ours)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Звірка та аналітика")
    sub = parser.add_subparsers(dest="command", required=True)
    p_rec = sub.add_parser("reconcile")
    p_rec.add_argument("dataset", nargs="?", help="набір у data/; за замовчуванням DATASET з .env")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("dataset", nargs="?")
    args = parser.parse_args()
    scope = Scope.of(Settings(), args.dataset)
    if args.command == "reconcile":
        run_reconcile(scope)
    else:
        evaluate(scope)


if __name__ == "__main__":
    main()
