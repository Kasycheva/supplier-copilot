"""Завантаження готового набору в базу через граф (з автопідтвердженням) і оцінка якості.

uv run python -X utf8 -m supplier_copilot.invoices load ua      # накладні й акти в базу
uv run python -X utf8 -m supplier_copilot.invoices eval ua      # точність розпізнавання й нормалізації
uv run python -X utf8 -m supplier_copilot.invoices eval-photos ua   # фото через модель (6 запитів до Gemini)
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

from supplier_copilot.config import DATA_ROOT, Settings
from supplier_copilot.invoices import repository as repo
from supplier_copilot.invoices.acts import extract_act, save_act
from supplier_copilot.invoices.extract_llm import extract_llm
from supplier_copilot.invoices.extract_pdf import extract_pdf
from supplier_copilot.invoices.graph import Deps, build_graph
from supplier_copilot.invoices.normalize import match_line
from supplier_copilot.invoices.validate import check_invoice
from supplier_copilot.scope import Scope


def _expected(dataset: str) -> tuple[Path, list[dict]]:
    out = DATA_ROOT / dataset / "generated"
    return out, json.loads((out / "expected" / "invoices.json").read_text(encoding="utf-8"))


def load(scope: Scope) -> None:
    out, expected = _expected(scope.dataset)
    started = time.perf_counter()
    statuses: Counter[str] = Counter()
    issue_codes: Counter[str] = Counter()
    methods: Counter[str] = Counter()
    # autocommit: кожна накладна зберігається своєю транзакцією (усередині save_invoice)
    with scope.connect(autocommit=True) as conn:
        deps = Deps(
            conn=conn, catalog=repo.load_catalog(conn), settings=scope.settings, company=scope.company, lang=scope.lang
        )
        graph = build_graph(deps)  # без checkpointer: автопідтвердження, паузи не буде
        for inv in sorted(expected, key=lambda i: (i["date"], i["file"])):
            content = (out / inv["file"]).read_bytes()
            doc_id, existed = repo.store_document(conn, content, inv["file"], "application/pdf", "invoice")
            if existed and conn.execute("SELECT 1 FROM core.invoices WHERE document_id = %s", (doc_id,)).fetchone():
                statuses["уже завантажено"] += 1
                continue
            result = graph.invoke({"document_id": doc_id, "auto_confirm": True})
            statuses[result["status"]] += 1
            issue_codes.update(i["code"] for i in result["issues"])
            methods.update(m["method"] or "—" for m in result["matches"])
        acts_loaded = 0
        for act_file in sorted((out / "acts").glob("*.pdf")):
            content = act_file.read_bytes()
            doc_id, _ = repo.store_document(conn, content, f"acts/{act_file.name}", "application/pdf", "act")
            if save_act(conn, extract_act(content, scope.lang), deps.catalog, doc_id):
                acts_loaded += 1
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM core.invoices), (SELECT count(*) FROM core.invoice_lines),"
            " (SELECT count(*) FROM core.acts)"
        ).fetchone()
    print(f"накладні: {dict(statuses)}")
    print(f"як зіставлено рядки: {dict(methods)}")
    print(f"знайдені проблеми: {dict(issue_codes) or 'немає'}")
    print(f"актів завантажено: {acts_loaded}")
    print(f"у базі: накладних {counts[0]}, рядків {counts[1]}, актів {counts[2]}")
    print(f"час: {time.perf_counter() - started:.0f} с")


def evaluate(scope: Scope) -> None:
    """Точність без бази: розпізнавання (поля й рядки) і нормалізація (код товару) проти еталона."""
    L = scope.lang
    out, expected = _expected(scope.dataset)
    with scope.connect() as conn:
        catalog = repo.load_catalog(conn)
    discrepancies = json.loads((out / "expected" / "discrepancies.json").read_text(encoding="utf-8"))
    # Крок «Перевірити» бачить лише помилки всередині самої накладної; решта — звірка з договором (етап 6)
    seen_on_upload = ("arithmetic_error", "vat_non_payer", "vat_rate_wrong")
    should_flag = {d["invoice_file"] for d in discrepancies if d["kind"] in seen_on_upload}
    flagged: set[str] = set()
    fields_ok = lines_total = lines_ok = matched = mismatched = 0
    for inv in expected:
        x = extract_pdf((out / inv["file"]).read_bytes(), L)
        fields_ok += (x.number, str(x.invoice_date), x.total) == (inv["number"], inv["date"], Decimal(inv["total"]))
        supplier = catalog.supplier_by_name(x.supplier_name)
        rates = {}
        for a in x.lines:
            code = match_line(a, supplier, catalog).product_code
            if code and catalog.products[code]["vat_rate"] is not None:
                rates[a.line_no] = (catalog.products[code]["name"], catalog.products[code]["vat_rate"])
        vat_payer = catalog.suppliers[supplier]["vat_payer"]
        if check_invoice(x, vat_payer, scope.company.vat_rate, L, rates):
            flagged.add(inv["file"])
        for a, b in zip(x.lines, inv["lines"], strict=True):
            lines_total += 1
            lines_ok += (a.written_name, a.amount) == (b["name"], Decimal(b["amount"]))
            if b["kind"] == "goods":
                code = match_line(a, supplier, catalog).product_code
                matched += code == b["product"]
                mismatched += code is not None and code != b["product"]
    goods = sum(1 for inv in expected for ln in inv["lines"] if ln["kind"] == "goods")
    print(f"розпізнавання: шапка правильна в {fields_ok}/{len(expected)} накладних, рядки {lines_ok}/{lines_total}")
    undecided = goods - matched - mismatched
    print(f"нормалізація: правильно {matched}/{goods} рядків товару, помилково {mismatched}, без рішення {undecided}")
    print(
        f"перевірка арифметики й ПДВ: знайдено {len(flagged & should_flag)}/{len(should_flag)} закладених, "
        f"хибних тривог {len(flagged - should_flag)}"
    )


def evaluate_photos(scope: Scope) -> None:
    settings = scope.settings
    out, expected = _expected(scope.dataset)
    by_file = {i["file"]: i for i in expected}
    photos = json.loads((out / "expected" / "photos.json").read_text(encoding="utf-8"))
    for p in photos:
        exp = by_file[p["invoice_file"]]
        started = time.perf_counter()
        x = extract_llm((out / p["photo"]).read_bytes(), "image/jpeg", settings)
        lines_ok = sum(
            (a.written_name, Decimal(a.amount).quantize(Decimal("0.01"))) == (b["name"], Decimal(b["amount"]))
            for a, b in zip(x.lines, exp["lines"], strict=False)
        )
        head_ok = (x.number, str(x.invoice_date), Decimal(x.total).quantize(Decimal("0.01"))) == (
            exp["number"],
            exp["date"],
            Decimal(exp["total"]),
        )
        print(
            f"{p['photo']}: шапка {'✓' if head_ok else '✗'}, рядки {lines_ok}/{len(exp['lines'])}, "
            f"{time.perf_counter() - started:.0f} с"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Завантаження накладних")
    parser.add_argument("command", choices=["load", "eval", "eval-photos"])
    parser.add_argument("dataset", nargs="?", help="набір у data/; за замовчуванням DATASET з .env")
    args = parser.parse_args()
    scope = Scope.of(Settings(), args.dataset)
    {"load": load, "eval": evaluate, "eval-photos": evaluate_photos}[args.command](scope)


if __name__ == "__main__":
    main()
