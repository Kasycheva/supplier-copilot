"""Командная строка: uv run python -X utf8 -m supplier_copilot.datagen ua"""

import argparse
import json
import time
from pathlib import Path

from supplier_copilot.datagen.generate import generate

DATA_ROOT = Path(__file__).resolve().parents[4] / "data"


def main() -> None:
    parser = argparse.ArgumentParser(description="Генерация демо-данных")
    parser.add_argument("dataset", help="папка набора в data/, например ua")
    parser.add_argument("--no-photos", action="store_true", help="не делать фото накладных (быстрее)")
    args = parser.parse_args()

    started = time.perf_counter()
    summary = generate(DATA_ROOT / args.dataset, photos=not args.no_photos)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Готово за {time.perf_counter() - started:.1f} с")


if __name__ == "__main__":
    main()
