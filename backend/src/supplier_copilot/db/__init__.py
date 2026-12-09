"""База даних: міграції, ролі, завантаження довідників.

Команди (з папки backend):
    uv run python -X utf8 -m supplier_copilot.db setup    # усе по черзі: roles → migrate → checkpoints → seed
    uv run python -X utf8 -m supplier_copilot.db status
"""
