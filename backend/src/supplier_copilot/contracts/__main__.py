"""Договори: завантаження готового набору, пошук, порівняння редакцій.

uv run python -X utf8 -m supplier_copilot.contracts load ua
uv run python -X utf8 -m supplier_copilot.contracts search "скільки днів на оплату" --supplier ZO
uv run python -X utf8 -m supplier_copilot.contracts compare ZO
uv run python -X utf8 -m supplier_copilot.contracts eval ua

Набір даних — аргумент dataset або --dataset (за замовчуванням DATASET з .env); кожен набір — своя база.
"""

from __future__ import annotations

import argparse
import time
from datetime import date

from supplier_copilot.config import DATA_ROOT, Settings
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.contracts.repository import extract_price_notice, save_contract, save_price_notice
from supplier_copilot.contracts.search import search_clauses
from supplier_copilot.invoices import repository as inv_repo
from supplier_copilot.scope import Scope


def load(dataset: str | None) -> None:
    scope = Scope.of(Settings(), dataset)
    L = scope.lang
    out = DATA_ROOT / scope.dataset / "generated"
    started = time.perf_counter()
    with scope.connect(autocommit=True) as conn:
        catalog = inv_repo.load_catalog(conn)
        docs = []
        for path in sorted((out / "contracts").glob("*.pdf")):
            content = path.read_bytes()
            docs.append((extract_contract(content, L), content, path))
        # Редакції за порядком набрання чинності: попередня отримує дату закінчення
        for doc, content, path in sorted(docs, key=lambda d: (d[0].supplier_name, d[0].effective_from)):
            doc_id, _ = inv_repo.store_document(conn, content, f"contracts/{path.name}", "application/pdf", "contract")
            _contract_id, version = save_contract(conn, doc, catalog, doc_id, scope.settings, L)
            print(f"  {path.name}: договір {doc.number}, редакція {version}, пунктів {len(doc.clauses)}")
        for path in sorted((out / "letters").glob("*.pdf")):
            content = path.read_bytes()
            doc_id, _ = inv_repo.store_document(conn, content, f"letters/{path.name}", "application/pdf", "letter")
            if save_price_notice(conn, extract_price_notice(content, L), catalog, doc_id):
                print(f"  {path.name}: лист про зміну ціни")
        # Накладні, завантажені до договорів, пов'язуємо з чинною на їхню дату редакцією
        linked = conn.execute(
            "UPDATE core.invoices i SET contract_id = c.id FROM core.contracts c"
            " WHERE i.contract_id IS NULL AND c.supplier_id = i.supplier_id AND c.effective_from <= i.invoice_date"
            " AND (c.effective_to IS NULL OR c.effective_to >= i.invoice_date)"
        ).rowcount
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM core.contracts), (SELECT count(*) FROM core.contract_clauses),"
            " (SELECT count(*) FROM core.contract_prices), (SELECT count(*) FROM core.price_notices)"
        ).fetchone()
    print(f"накладних прив'язано до договорів: {linked}")
    print(f"у базі: договорів {counts[0]}, пунктів {counts[1]}, цін {counts[2]}, листів {counts[3]}")
    print(f"час: {time.perf_counter() - started:.0f} с")


def search(question: str, supplier: str | None, on: str | None, dataset: str | None) -> None:
    scope = Scope.of(Settings(), dataset)
    with scope.connect() as conn:
        hits = search_clauses(
            conn, question, scope.settings, supplier_code=supplier, on_date=date.fromisoformat(on) if on else None
        )
    for h in hits:
        ref = scope.lang.t("refs.clause", number=h.contract_number, version=h.version, clause=h.clause_no)
        print(f"{h.similarity:.3f}  {h.supplier_code} {ref}: {h.body[:110]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Договори")
    sub = parser.add_subparsers(dest="command", required=True)
    p_load = sub.add_parser("load")
    p_load.add_argument("dataset", nargs="?")
    p_search = sub.add_parser("search")
    p_search.add_argument("question")
    p_search.add_argument("--supplier")
    p_search.add_argument("--on", help="дата YYYY-MM-DD: яка редакція потрібна")
    p_search.add_argument("--dataset")
    p_cmp = sub.add_parser("compare")
    p_cmp.add_argument("supplier")
    p_cmp.add_argument("--refresh", action="store_true", help="порівняти заново, не брати збережений результат")
    p_cmp.add_argument("--dataset")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("dataset", nargs="?")
    args = parser.parse_args()

    if args.command == "load":
        load(args.dataset)
    elif args.command == "search":
        search(args.question, args.supplier, args.on, args.dataset)
    elif args.command == "compare":
        from supplier_copilot.contracts.compare import print_comparison

        print_comparison(args.supplier, refresh=args.refresh, dataset=args.dataset)
    elif args.command == "eval":
        from supplier_copilot.contracts.compare import evaluate

        evaluate(args.dataset)


if __name__ == "__main__":
    main()
