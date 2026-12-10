"""uv run python -X utf8 -m supplier_copilot.db {setup|roles|database|migrate|checkpoints|seed|status|reset-documents}

--dataset en — працювати з базою набору en (DATASET_DATABASES у .env); setup створить її, якщо немає.

reset-documents видаляє завантажені документи (накладні, договори, акти й пораховане з них) —
лише з явним підтвердженням: --yes
"""

import argparse

from supplier_copilot.config import Settings
from supplier_copilot.db import admin


def main() -> None:
    parser = argparse.ArgumentParser(description="Адміністрування бази")
    parser.add_argument(
        "command",
        choices=["setup", "roles", "database", "migrate", "checkpoints", "seed", "status", "reset-documents"],
    )
    parser.add_argument("--dataset", help="набір у data/; за замовчуванням DATASET з .env")
    parser.add_argument("--yes", action="store_true", help="підтвердження для reset-documents")
    args = parser.parse_args()

    if args.command == "reset-documents" and not args.yes:
        raise SystemExit("reset-documents видалить усі завантажені документи. Повторіть із --yes, якщо ви впевнені.")

    steps = {
        "roles": ["roles"],
        "database": ["database"],
        "migrate": ["migrate"],
        "seed": ["seed"],
        "status": ["status"],
        "checkpoints": ["checkpoints"],
        "reset-documents": ["reset-documents"],
        "setup": ["roles", "database", "migrate", "checkpoints", "seed", "status"],
    }[args.command]
    for step in steps:
        settings = Settings()  # читаємо .env заново: крок roles міг його доповнити
        dataset = args.dataset or settings.dataset
        print(f"== {step}")
        if step == "roles":
            result = admin.ensure_roles(settings)
        else:
            action = {
                "database": admin.ensure_database,
                "migrate": admin.migrate,
                "checkpoints": admin.checkpoints,
                "seed": admin.seed,
                "status": admin.status,
                "reset-documents": admin.reset_documents,
            }[step]
            result = action(settings, dataset)
        for line in result:
            print("  ", line)


if __name__ == "__main__":
    main()
