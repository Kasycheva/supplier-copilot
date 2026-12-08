# Supplier Intelligence Copilot

> Черновик. Полный README (история проекта, архитектура, инструменты, скриншоты, демо) пишется на этапе 9.

AI-помощник по поставщикам для сети пекарен: сравнивает версии договоров, распознаёт накладные, сверяет цены с договором с учётом ПДВ и отвечает на вопросы со ссылкой на источник. Все компании, люди и реквизиты в документах вымышлены; совпадения случайны.

## Структура

| Папка | Что там |
|---|---|
| `backend/` | Python 3.12, FastAPI, LangChain, LangGraph |
| `frontend/` | React + TypeScript (Vite) |
| `data/` | Демо-данные (генерируются скриптом) |
| `docs/` | Прогресс, учебные материалы |

## Локальный запуск

Нужны: [uv](https://docs.astral.sh/uv/), Node.js 24, Git.

```bash
# Бэкенд (терминал 1)
cd backend
uv sync
uv run uvicorn supplier_copilot.api.main:app --reload

# Фронтенд (терминал 2)
cd frontend
npm install
npm run dev
```

На Windows ARM64 перед первым `uv sync` создайте окружение на x64:
`uv venv --python cpython-3.12-windows-x86_64-none`.

Открыть http://localhost:5173. Страница должна показать «Сервер работает».

## Проверки

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run lint
```
