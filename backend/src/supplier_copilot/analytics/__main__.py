"""Сверка и аналитика из командной строки.

uv run python -X utf8 -m supplier_copilot.analytics reconcile      # пересчитать расхождения
uv run python -X utf8 -m supplier_copilot.analytics eval ua        # сравнить с эталоном
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from decimal import Decimal

import psycopg

from supplier_copilot.analytics.reconcile import reconcile, refresh_terms
from supplier_copilot.company import vat_rate
from supplier_copilot.config import Settings
from supplier_copilot.datagen.money import fmt_money
from supplier_copilot.db.admin import DATA_ROOT


def run_reconcile(settings: Settings) -> list:
    with psycopg.connect(settings.database_url_app.get_secret_value(), autocommit=True) as conn:
        contracts = refresh_terms(conn)
        findings = reconcile(conn, vat_rate(settings.dataset))
    total = sum((f.overpayment for f in findings), Decimal(0))
    print(f"условия договоров обновлены: {contracts}")
    print(f"расхождений: {len(findings)}, под вопросом: {fmt_money(total)} грн с ПДВ")
    for kind, n in Counter(f.kind for f in findings).most_common():
        print(f"  {kind}: {n}")
    return findings


def evaluate(dataset: str) -> None:
    settings = Settings()
    run_reconcile(settings)
    expected = json.loads((DATA_ROOT / dataset / "generated" / "expected" / "discrepancies.json").read_text("utf-8"))
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        ours = conn.execute(
            "SELECT f.kind, s.code, i.number, f.overpayment FROM core.findings f"
            " JOIN core.invoices i ON i.id = f.invoice_id JOIN core.suppliers s ON s.id = i.supplier_id"
        ).fetchall()
    remaining = list(ours)
    found = exact = 0
    for e in expected:
        match = next(
            (o for o in remaining if (o[0], o[1], o[2]) == (e["kind"], e["supplier"], e["invoice_number"])), None
        )
        if match is None:
            print(f"  не найдено: {e['id']} {e['kind']} {e['invoice_number']} ({e['overpayment']})")
            continue
        remaining.remove(match)
        found += 1
        if match[3] == Decimal(e["overpayment"]):
            exact += 1
        else:
            print(f"  сумма расходится: {e['id']} {e['kind']}: эталон {e['overpayment']}, у нас {match[3]}")
    extra = [o for o in remaining if o[3] != 0 or o[0] not in ("arithmetic_error",)]
    for o in extra:
        print(f"  лишнее: {o[0]} {o[1]} {o[2]} {o[3]}")
    total_expected = sum(Decimal(e["overpayment"]) for e in expected)
    total_ours = sum(o[3] for o in ours)
    print(f"\nнайдено {found}/{len(expected)}, сумма совпала {exact}/{found}, лишних {len(extra)}")
    print(f"под вопросом: эталон {fmt_money(total_expected)}, у нас {fmt_money(total_ours)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Сверка и аналитика")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("reconcile")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("dataset", nargs="?", default="ua")
    args = parser.parse_args()
    if args.command == "reconcile":
        run_reconcile(Settings())
    else:
        evaluate(args.dataset)


if __name__ == "__main__":
    main()
