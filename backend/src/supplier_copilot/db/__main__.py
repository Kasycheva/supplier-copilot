"""uv run python -X utf8 -m supplier_copilot.db {setup|roles|migrate|checkpoints|seed|status|reset-documents}

reset-documents удаляет загруженные документы (накладные, договоры, акты и посчитанное из них) —
только с явным подтверждением: --yes
"""

import argparse

from supplier_copilot.config import Settings
from supplier_copilot.db import admin


def main() -> None:
    parser = argparse.ArgumentParser(description="Администрирование базы")
    parser.add_argument(
        "command", choices=["setup", "roles", "migrate", "checkpoints", "seed", "status", "reset-documents"]
    )
    parser.add_argument("--dataset", default="ua", help="набор справочников в data/")
    parser.add_argument("--yes", action="store_true", help="подтверждение для reset-documents")
    args = parser.parse_args()

    if args.command == "reset-documents" and not args.yes:
        raise SystemExit("reset-documents удалит все загруженные документы. Повторите с --yes, если вы уверены.")

    steps = {
        "roles": ["roles"],
        "migrate": ["migrate"],
        "seed": ["seed"],
        "status": ["status"],
        "checkpoints": ["checkpoints"],
        "reset-documents": ["reset-documents"],
        "setup": ["roles", "migrate", "checkpoints", "seed", "status"],
    }[args.command]
    for step in steps:
        settings = Settings()  # читаем .env заново: шаг roles мог его дополнить
        print(f"== {step}")
        actions = {
            "roles": admin.ensure_roles,
            "migrate": admin.migrate,
            "checkpoints": admin.checkpoints,
            "seed": lambda s: admin.seed(s, args.dataset),
            "status": admin.status,
            "reset-documents": admin.reset_documents,
        }
        result = actions[step](settings)
        for line in result:
            print("  ", line)


if __name__ == "__main__":
    main()
