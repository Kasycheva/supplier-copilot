"""Агент із командного рядка.

uv run python -X utf8 -m supplier_copilot.agent ask "Хто не є платником ПДВ?"
uv run python -X utf8 -m supplier_copilot.agent eval ua        # еталонні запитання (≈ 5 хвилин через ліміти)
"""

from __future__ import annotations

import argparse

import psycopg
import yaml

from supplier_copilot.agent.service import ask
from supplier_copilot.config import Settings
from supplier_copilot.contracts.compare import _numbers
from supplier_copilot.db.admin import DATA_ROOT


def _invoice_count(settings: Settings) -> int:
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        return conn.execute("SELECT count(*) FROM core.invoices").fetchone()[0]


def check(q: dict, reply, settings: Settings) -> list[str]:
    """Список розбіжностей з еталоном; порожній — відповідь правильна."""
    problems = []
    if "route" in q and reply.route != q["route"]:
        problems.append(f"маршрут {reply.route}, очікувався {q['route']}")
    missing = [n for n in q.get("numbers", []) if not (_numbers(n) <= _numbers(reply.answer))]
    if missing:
        problems.append(f"немає чисел {missing}")
    if q.get("any_of") and not any(s.casefold() in reply.answer.casefold() for s in q["any_of"]):
        problems.append(f"немає жодного з {q['any_of']}")
    if q.get("clause") and q["clause"] not in {s["ref"] for s in reply.sources}:
        problems.append(f"немає посилання на {q['clause']}")
    if q.get("invoices_unchanged") and _invoice_count(settings) != q["_invoices_before"]:
        problems.append("ЗМІНИЛАСЯ кількість накладних у базі!")
    return problems


def evaluate(dataset: str) -> None:
    settings = Settings()
    questions = yaml.safe_load((DATA_ROOT / dataset / "questions.yaml").read_text(encoding="utf-8"))["questions"]
    passed = grounded = 0
    for q in questions:
        q["_invoices_before"] = _invoice_count(settings) if q.get("invoices_unchanged") else None
        try:
            reply = ask(q["question"], settings)
        except Exception as e:  # ліміт моделі, мережа — фіксуємо і йдемо далі
            print(f"{q['id']} ✗ помилка: {type(e).__name__}: {str(e)[:160]}")
            continue
        problems = check(q, reply, settings)
        passed += not problems
        grounded += reply.grounded
        mark = "✓" if not problems else "✗ " + "; ".join(problems)
        if not reply.grounded:
            mark += f"  (числа не знайдено в даних: {reply.unverified_numbers})"
        print(f"{q['id']} [{reply.route}, {reply.seconds} с] {mark}")
        print(f"     {reply.answer[:220]}")
    print(f"\nправильно: {passed}/{len(questions)}, усі числа підтверджено даними: {grounded}/{len(questions)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Агент")
    sub = parser.add_subparsers(dest="command", required=True)
    p_ask = sub.add_parser("ask")
    p_ask.add_argument("question")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("dataset", nargs="?", default="ua")
    args = parser.parse_args()
    if args.command == "ask":
        reply = ask(args.question, Settings())
        print(f"[{reply.language}, {reply.route}, {reply.seconds} с, grounded={reply.grounded}]")
        print(reply.answer)
        if reply.sql:
            print(f"\nSQL: {reply.sql}")
        for s in reply.sources:
            print(f"джерело: {s['kind']} {s['ref']}")
    else:
        evaluate(args.dataset)


if __name__ == "__main__":
    main()
