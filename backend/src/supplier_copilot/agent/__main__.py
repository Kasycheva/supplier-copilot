"""Агент із командного рядка.

uv run python -X utf8 -m supplier_copilot.agent ask "Хто не є платником ПДВ?"
uv run python -X utf8 -m supplier_copilot.agent eval ua        # еталонні запитання (≈ 5 хвилин через ліміти)
uv run python -X utf8 -m supplier_copilot.agent snapshot ua    # готові відповіді на приклади для публічної версії
"""

from __future__ import annotations

import argparse
import json
import time

import yaml

from supplier_copilot.agent import canned
from supplier_copilot.agent.service import ask
from supplier_copilot.config import DATA_ROOT, Settings
from supplier_copilot.contracts.compare import _numbers
from supplier_copilot.scope import Scope


def _invoice_count(scope: Scope) -> int:
    with scope.connect() as conn:
        return conn.execute("SELECT count(*) FROM core.invoices").fetchone()[0]


def check(q: dict, reply, scope: Scope) -> list[str]:
    """Список розбіжностей з еталоном; порожній — відповідь правильна."""
    problems = []
    if "route" in q and reply.route != q["route"]:
        problems.append(f"маршрут {reply.route}, очікувався {q['route']}")
    missing = [n for n in q.get("numbers", []) if not (_numbers(n, scope.lang) <= _numbers(reply.answer, scope.lang))]
    if missing:
        problems.append(f"немає чисел {missing}")
    if q.get("any_of") and not any(s.casefold() in reply.answer.casefold() for s in q["any_of"]):
        problems.append(f"немає жодного з {q['any_of']}")
    if q.get("clause") and q["clause"] not in {s["ref"] for s in reply.sources}:
        problems.append(f"немає посилання на {q['clause']}")
    if q.get("invoices_unchanged") and _invoice_count(scope) != q["_invoices_before"]:
        problems.append("ЗМІНИЛАСЯ кількість накладних у базі!")
    return problems


def evaluate(scope: Scope) -> None:
    questions = yaml.safe_load((DATA_ROOT / scope.dataset / "questions.yaml").read_text(encoding="utf-8"))["questions"]
    passed = grounded = 0
    for q in questions:
        q["_invoices_before"] = _invoice_count(scope) if q.get("invoices_unchanged") else None
        try:
            reply = ask(q["question"], scope)
        except Exception as e:  # ліміт моделі, мережа — фіксуємо і йдемо далі
            print(f"{q['id']} ✗ помилка: {type(e).__name__}: {str(e)[:160]}")
            continue
        problems = check(q, reply, scope)
        passed += not problems
        grounded += reply.grounded
        mark = "✓" if not problems else "✗ " + "; ".join(problems)
        if not reply.grounded:
            mark += f"  (числа не знайдено в даних: {reply.unverified_numbers})"
        print(f"{q['id']} [{reply.route}, {reply.seconds} с] {mark}")
        print(f"     {reply.answer[:220]}")
    print(f"\nправильно: {passed}/{len(questions)}, усі числа підтверджено даними: {grounded}/{len(questions)}")


def snapshot(scope: Scope, attempts: int = 4, pause_s: float = 45) -> None:
    """Ставить приклади запитань, перевіряє відповіді за еталоном і зберігає лише правильні й підтверджені даними.

    Безкоштовний ключ іноді дає 429/503, а модель — неточну відповідь: кожне запитання пробується кілька разів
    з паузою. Уже збережені відповіді не перезаписуються й не втрачаються.
    """
    questions = yaml.safe_load((DATA_ROOT / scope.dataset / "questions.yaml").read_text(encoding="utf-8"))["questions"]
    file = canned.path(scope.dataset)
    saved: dict[str, dict] = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    for q in (q for q in questions if q.get("example")):
        if q["question"] in saved:
            print(f"{q['id']} ✓ уже збережено")
            continue
        for attempt in range(1, attempts + 1):
            try:
                reply = ask(q["question"], scope)
            except Exception as e:  # ліміт моделі, мережа
                print(f"{q['id']} спроба {attempt}: помилка {type(e).__name__}")
                time.sleep(pause_s)
                continue
            problems = check(q, reply, scope)
            if problems or not reply.grounded:
                print(f"{q['id']} спроба {attempt}: {'; '.join(problems) or 'числа не підтверджено даними'}")
                continue
            saved[q["question"]] = reply.model_dump()
            print(f"{q['id']} ✓ збережено")
            break
        else:
            print(f"{q['id']} ✗ не збережено")
    file.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(1 for q in questions if q.get("example"))
    print(f"\nготових відповідей: {len(saved)} з {total} → {file}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Агент")
    sub = parser.add_subparsers(dest="command", required=True)
    p_ask = sub.add_parser("ask")
    p_ask.add_argument("question")
    p_ask.add_argument("--dataset", help="набір у data/; за замовчуванням DATASET з .env")
    p_eval = sub.add_parser("eval")
    p_eval.add_argument("dataset", nargs="?")
    p_snap = sub.add_parser("snapshot")
    p_snap.add_argument("dataset", nargs="?")
    args = parser.parse_args()
    scope = Scope.of(Settings(), args.dataset)
    if args.command == "ask":
        reply = ask(args.question, scope)
        print(f"[{reply.language}, {reply.route}, {reply.seconds} с, grounded={reply.grounded}]")
        print(reply.answer)
        if reply.sql:
            print(f"\nSQL: {reply.sql}")
        for s in reply.sources:
            print(f"джерело: {s['kind']} {s['ref']}")
    elif args.command == "snapshot":
        snapshot(scope)
    else:
        evaluate(scope)


if __name__ == "__main__":
    main()
