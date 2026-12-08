"""База данных: миграции, роли, загрузка справочников.

Команды (из папки backend):
    uv run python -X utf8 -m supplier_copilot.db setup    # всё по порядку: roles → migrate → checkpoints → seed
    uv run python -X utf8 -m supplier_copilot.db status
"""
