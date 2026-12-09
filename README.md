# Supplier Intelligence Copilot

> Чернетка. Повний README (історія проєкту, архітектура, інструменти, скриншоти, посилання на публічну версію) пишеться на етапі 9.

AI-помічник із постачальників для мережі пекарень: порівнює редакції договорів, розпізнає накладні, звіряє ціни з договором з урахуванням ПДВ і відповідає на запитання з посиланням на джерело. Усі компанії, люди й реквізити в документах вигадані; збіги випадкові.

## Структура

| Папка | Що там |
|---|---|
| `backend/` | Python 3.12, FastAPI, LangChain, LangGraph |
| `frontend/` | React + TypeScript (Vite) |
| `data/` | Дані проєкту (генеруються скриптом) |
| `docs/` | Прогрес, навчальні матеріали |

## Локальний запуск

Потрібні: [uv](https://docs.astral.sh/uv/), Node.js 24, Git.

```bash
# Бекенд (термінал 1)
cd backend
uv sync
uv run uvicorn supplier_copilot.api.main:app --reload

# Фронтенд (термінал 2)
cd frontend
npm install
npm run dev
```

На Windows ARM64 перед першим `uv sync` створіть оточення на x64:
`uv venv --python cpython-3.12-windows-x86_64-none`.

Налаштування — `backend/.env` (зразок: `backend/.env.example`). Перше налаштування бази й завантаження готового набору:

```bash
cd backend
uv run python -X utf8 -m supplier_copilot.db setup            # ролі, міграції, довідники
uv run python -X utf8 -m supplier_copilot.contracts load ua   # договори й пошук за змістом
uv run python -X utf8 -m supplier_copilot.invoices load ua    # накладні й акти
uv run python -X utf8 -m supplier_copilot.analytics reconcile # звірка з договором
```

Відкрити http://localhost:5173: екрани «Огляд», «Договори», «Накладні», «Аналітика», «Агент».

Режим публічної версії (завантаження документів вимкнено на сервері): `ENVIRONMENT=demo ALLOW_UPLOADS=false`.

Кнопка «Хочу так на моїх документах» з'являється, коли в `backend/.env` задано `CONTACT_URL` (наприклад, `mailto:…`).

## Перевірки

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run lint
```
