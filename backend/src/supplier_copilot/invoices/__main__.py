"""Загрузка готового набора в базу через граф (с автоподтверждением) и оценка качества.

uv run python -X utf8 -m supplier_copilot.invoices load ua      # накладные и акты в базу
uv run python -X utf8 -m supplier_copilot.invoices eval ua      # точность распознавания и нормализации
uv run python -X utf8 -m supplier_copilot.invoices eval-photos ua   # фото через модель (6 запросов к Gemini)
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

import psycopg

from supplier_copilot.config import Settings
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.db.admin import DATA_ROOT
from supplier_copilot.invoices import repository as repo
from supplier_copilot.invoices.acts import extract_act, save_act
from supplier_copilot.invoices.extract_llm import extract_llm
from supplier_copilot.invoices.extract_pdf import extract_pdf
from supplier_copilot.invoices.graph import Deps, build_graph
from supplier_copilot.invoices.normalize import match_line
from supplier_copilot.invoices.validate import check_invoice


def _expected(dataset: str) -> tuple[Path, list[dict]]:
    out = DATA_ROOT / dataset / "generated"
    return out, json.loads((out / "expected" / "invoices.json").read_text(encoding="utf-8"))


def load(dataset: str) -> None:
    settings = Settings()
    out, expected = _expected(dataset)
    vat_rate = load_dataset(DATA_ROOT / dataset).company.vat_rate
    started = time.perf_counter()
    statuses: Counter[str] = Counter()
    issue_codes: Counter[str] = Counter()
    methods: Counter[str] = Counter()
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        conn.autocommit = True  # каждая накладная сохраняется своей транзакцией (внутри save_invoice)
        deps = Deps(conn=conn, catalog=repo.load_catalog(conn), settings=settings, vat_rate=vat_rate)
        graph = build_graph(deps)  # без checkpointer: автоподтверждение, паузы не будет
        for inv in sorted(expected, key=lambda i: (i["date"], i["file"])):
            content = (out / inv["file"]).read_bytes()
            doc_id, existed = repo.store_document(conn, content, inv["file"], "application/pdf", "invoice")
            if existed and conn.execute("SELECT 1 FROM core.invoices WHERE document_id = %s", (doc_id,)).fetchone():
                statuses["уже загружена"] += 1
                continue
            result = graph.invoke({"document_id": doc_id, "auto_confirm": True})
            statuses[result["status"]] += 1
            issue_codes.update(i["code"] for i in result["issues"])
            methods.update(m["method"] or "—" for m in result["matches"])
        acts_loaded = 0
        for act_file in sorted((out / "acts").glob("*.pdf")):
            content = act_file.read_bytes()
            doc_id, _ = repo.store_document(conn, content, f"acts/{act_file.name}", "application/pdf", "act")
            if save_act(conn, extract_act(content), deps.catalog, doc_id):
                acts_loaded += 1
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM core.invoices), (SELECT count(*) FROM core.invoice_lines),"
            " (SELECT count(*) FROM core.acts)"
        ).fetchone()
    print(f"накладные: {dict(statuses)}")
    print(f"как сопоставлены строки: {dict(methods)}")
    print(f"найденные проблемы: {dict(issue_codes) or 'нет (шаг «Проверить» ещё не написан)'}")
    print(f"актов загружено: {acts_loaded}")
    print(f"в базе: накладных {counts[0]}, строк {counts[1]}, актов {counts[2]}")
    print(f"время: {time.perf_counter() - started:.0f} с")


def evaluate(dataset: str) -> None:
    """Точность без базы: распознавание (поля и строки) и нормализация (код товара) против эталона."""
    settings = Settings()
    out, expected = _expected(dataset)
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        catalog = repo.load_catalog(conn)
    vat_rate = load_dataset(DATA_ROOT / dataset).company.vat_rate
    discrepancies = json.loads((out / "expected" / "discrepancies.json").read_text(encoding="utf-8"))
    # Шаг «Проверить» видит только ошибки внутри самой накладной; остальное — сверка с договором (этап 6)
    should_flag = {d["invoice_file"] for d in discrepancies if d["kind"] in ("arithmetic_error", "vat_non_payer")}
    flagged: set[str] = set()
    fields_ok = lines_total = lines_ok = matched = mismatched = 0
    for inv in expected:
        x = extract_pdf((out / inv["file"]).read_bytes())
        fields_ok += (x.number, str(x.invoice_date), x.total) == (inv["number"], inv["date"], Decimal(inv["total"]))
        supplier = catalog.supplier_by_name(x.supplier_name)
        if check_invoice(x, vat_payer=catalog.suppliers[supplier]["vat_payer"], vat_rate=vat_rate):
            flagged.add(inv["file"])
        for a, b in zip(x.lines, inv["lines"], strict=True):
            lines_total += 1
            lines_ok += (a.written_name, a.amount) == (b["name"], Decimal(b["amount"]))
            if b["kind"] == "goods":
                code = match_line(a, supplier, catalog).product_code
                matched += code == b["product"]
                mismatched += code is not None and code != b["product"]
    goods = sum(1 for inv in expected for ln in inv["lines"] if ln["kind"] == "goods")
    print(f"распознавание: шапка верна в {fields_ok}/{len(expected)} накладных, строки {lines_ok}/{lines_total}")
    undecided = goods - matched - mismatched
    print(f"нормализация: верно {matched}/{goods} строк товара, ошибочно {mismatched}, без решения {undecided}")
    print(
        f"проверка арифметики и ПДВ: найдено {len(flagged & should_flag)}/{len(should_flag)} заложенных, "
        f"ложных тревог {len(flagged - should_flag)}"
    )


def evaluate_photos(dataset: str) -> None:
    settings = Settings()
    out, expected = _expected(dataset)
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
            f"{p['photo']}: шапка {'✓' if head_ok else '✗'}, строки {lines_ok}/{len(exp['lines'])}, "
            f"{time.perf_counter() - started:.0f} с"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Загрузка накладных")
    parser.add_argument("command", choices=["load", "eval", "eval-photos"])
    parser.add_argument("dataset", nargs="?", default="ua")
    args = parser.parse_args()
    {"load": load, "eval": evaluate, "eval-photos": evaluate_photos}[args.command](args.dataset)


if __name__ == "__main__":
    main()
