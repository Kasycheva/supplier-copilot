"""Договоры: загрузка готового набора, поиск, сравнение редакций.

uv run python -X utf8 -m supplier_copilot.contracts load ua
uv run python -X utf8 -m supplier_copilot.contracts search "скільки днів на оплату" --supplier ZO
uv run python -X utf8 -m supplier_copilot.contracts compare ZO
uv run python -X utf8 -m supplier_copilot.contracts eval ua
"""

from __future__ import annotations

import argparse
import time
from datetime import date

import psycopg

from supplier_copilot.config import Settings
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.contracts.repository import extract_price_notice, save_contract, save_price_notice
from supplier_copilot.contracts.search import search_clauses
from supplier_copilot.db.admin import DATA_ROOT
from supplier_copilot.invoices import repository as inv_repo


def load(dataset: str) -> None:
    settings = Settings()
    out = DATA_ROOT / dataset / "generated"
    started = time.perf_counter()
    with psycopg.connect(settings.database_url_app.get_secret_value(), autocommit=True) as conn:
        catalog = inv_repo.load_catalog(conn)
        docs = []
        for path in sorted((out / "contracts").glob("*.pdf")):
            content = path.read_bytes()
            docs.append((extract_contract(content), content, path))
        # Редакции по порядку вступления в силу: предыдущая получает дату окончания
        for doc, content, path in sorted(docs, key=lambda d: (d[0].supplier_name, d[0].effective_from)):
            doc_id, _ = inv_repo.store_document(conn, content, f"contracts/{path.name}", "application/pdf", "contract")
            _contract_id, version = save_contract(conn, doc, catalog, doc_id, settings)
            print(f"  {path.name}: договор {doc.number}, редакция {version}, пунктов {len(doc.clauses)}")
        for path in sorted((out / "letters").glob("*.pdf")):
            content = path.read_bytes()
            doc_id, _ = inv_repo.store_document(conn, content, f"letters/{path.name}", "application/pdf", "letter")
            if save_price_notice(conn, extract_price_notice(content), catalog, doc_id):
                print(f"  {path.name}: письмо об изменении цены")
        # Накладные, загруженные до договоров, связываем с действующей на их дату редакцией
        linked = conn.execute(
            "UPDATE core.invoices i SET contract_id = c.id FROM core.contracts c"
            " WHERE i.contract_id IS NULL AND c.supplier_id = i.supplier_id AND c.effective_from <= i.invoice_date"
            " AND (c.effective_to IS NULL OR c.effective_to >= i.invoice_date)"
        ).rowcount
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM core.contracts), (SELECT count(*) FROM core.contract_clauses),"
            " (SELECT count(*) FROM core.contract_prices), (SELECT count(*) FROM core.price_notices)"
        ).fetchone()
    print(f"накладных привязано к договорам: {linked}")
    print(f"в базе: договоров {counts[0]}, пунктов {counts[1]}, цен {counts[2]}, писем {counts[3]}")
    print(f"время: {time.perf_counter() - started:.0f} с")


def search(question: str, supplier: str | None, on: str | None) -> None:
    settings = Settings()
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        hits = search_clauses(
            conn, question, settings, supplier_code=supplier, on_date=date.fromisoformat(on) if on else None
        )
    for h in hits:
        print(
            f"{h.similarity:.3f}  {h.supplier_code} {h.contract_number} ред.{h.version} п.{h.clause_no}: {h.body[:110]}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Договоры")
    sub = parser.add_subparsers(dest="command", required=True)
    p_load = sub.add_parser("load")
    p_load.add_argument("dataset", nargs="?", default="ua")
    p_search = sub.add_parser("search")
    p_search.add_argument("question")
    p_search.add_argument("--supplier")
    p_search.add_argument("--on", help="дата YYYY-MM-DD: какая редакция нужна")
    p_cmp = sub.add_parser("compare")
    p_cmp.add_argument("supplier")
    p_cmp.add_argument("--refresh", action="store_true", help="сравнить заново, не брать сохранённый результат")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("dataset", nargs="?", default="ua")
    args = parser.parse_args()

    if args.command == "load":
        load(args.dataset)
    elif args.command == "search":
        search(args.question, args.supplier, args.on)
    elif args.command == "compare":
        from supplier_copilot.contracts.compare import print_comparison

        print_comparison(args.supplier, refresh=args.refresh)
    elif args.command == "eval":
        from supplier_copilot.contracts.compare import evaluate

        evaluate(args.dataset)


if __name__ == "__main__":
    main()
