# Этап 0. Окружение: «готовим кухню»

## Что построено

Пустая, но рабочая основа проекта: две части, которые уже общаются между собой.

```
Браузер ──► фронтенд (React, порт 5173) ──/api──► бэкенд (FastAPI, порт 8000)
             «витрина»                             «цех»
```

Пока бэкенд умеет одно: отвечать на `/api/health`, что он работает. Фронтенд спрашивает его и показывает «✅ Сервер работает».

## Карта файлов

```
supplier-copilot/
├─ .gitignore          что НЕ попадает в git (.env, .venv, node_modules)
├─ .gitattributes      одинаковые переносы строк в Windows и Linux
├─ README.md           как запустить (полная версия на этапе 9)
├─ CLAUDE.md           бриф проекта для агента
├─ backend/            всё на Python
│  ├─ pyproject.toml   паспорт проекта и список библиотек  (≈ package.json)
│  ├─ uv.lock          точные версии всех библиотек        (≈ package-lock.json)
│  ├─ .python-version  «нужен Python 3.12»                 (≈ .nvmrc)
│  ├─ .env.example     образец настроек без ключей
│  ├─ .venv/           установленные библиотеки            (≈ node_modules, в git не идёт)
│  ├─ src/supplier_copilot/
│  │  ├─ config.py     чтение настроек из .env
│  │  └─ api/main.py   сервер FastAPI
│  └─ tests/           тесты (pytest)
├─ frontend/           всё на React + TypeScript
│  ├─ vite.config.ts   настройки Vite: прокси /api и тесты
│  └─ src/
│     ├─ App.tsx       страница
│     ├─ api/health.ts запрос к бэкенду
│     └─ App.test.tsx  тесты (Vitest)
├─ data/               демо-данные (этап 1)
└─ docs/               прогресс и учебные файлы
```

## Зачем каждый инструмент

| Инструмент | Что делает | Аналогия |
|---|---|---|
| **uv** | Ставит Python и библиотеки, запускает команды | npm + nvm в одном |
| **Python 3.12 x64** | Язык бэкенда. x64, потому что часть AI-библиотек выходит только под x64; Windows на ARM запускает его через эмуляцию | Программа «с переводчиком» |
| **Виртуальное окружение `.venv`** | Отдельная «коробка» с библиотеками только этого проекта. Системный Python не трогаем | `node_modules` у каждого проекта свой |
| **FastAPI** | Принимает HTTP-запросы и отдаёт ответы | Express в Node.js; вебхук-узел в n8n |
| **Pydantic** | Описывает форму данных и проверяет её | Типы TypeScript, но проверяются во время работы |
| **pydantic-settings** | Читает настройки из `.env` и проверяет их | `process.env` + dotenv, с проверкой типов |
| **pytest** | Запускает тесты | Jest / Vitest |
| **ruff** | Проверяет стиль и частые ошибки Python | ESLint + Prettier |
| **pip-audit** | Ищет известные уязвимости в библиотеках | `npm audit` |
| **Vite** | Собирает и запускает фронтенд | — (вы его знаете) |
| **Vitest + Testing Library** | Тесты для React-компонентов | Jest + React Testing Library |

Библиотеки на будущие этапы уже установлены и проверены: LangChain, LangGraph, langchain-google-genai (Gemini), langgraph-checkpoint-postgres (сохранение пауз графа), psycopg (связь с Postgres), pgvector (поиск по смыслу), pdfplumber (чтение PDF).

## Ключевые строки кода

### 1. Настройки: `backend/src/supplier_copilot/config.py`

```python
class Settings(BaseSettings):
    environment: str = "local"
    google_api_key: SecretStr | None = None
```

- `class Settings(BaseSettings):` — новый класс на основе готового. В JS: `class Settings extends BaseSettings {}`. В Python родитель пишется в скобках.
- `environment: str = "local"` — поле с типом и значением по умолчанию. Как в TypeScript `environment: string = "local"`. pydantic-settings сам ищет переменную `ENVIRONMENT` в `.env`.
- `SecretStr | None` — «секретная строка или ничего». В TS: `SecretStr | null`. `SecretStr` при печати показывает `**********`, поэтому ключ случайно не попадёт в лог.
- **Отступы вместо фигурных скобок.** В Python тело класса и функции определяется отступом в 4 пробела, а не `{ }`.

```python
@lru_cache
def get_settings() -> Settings:
    return Settings()
```

- `def` — объявление функции (`function` в JS). `-> Settings` — тип результата (как `): Settings` в TS).
- `@lru_cache` — **декоратор**: «обёртка» над функцией. Здесь он запоминает результат, и `.env` читается один раз. В JS похоже на `memoize(getSettings)`.

### 2. Сервер: `backend/src/supplier_copilot/api/main.py`

```python
app = FastAPI(title=settings.app_name)

class HealthResponse(BaseModel):
    status: str

@app.get("/api/health")
def health() -> HealthResponse:
    return HealthResponse(status="ok", ...)
```

- `@app.get("/api/health")` — декоратор, который регистрирует адрес. В Express: `app.get('/api/health', (req, res) => ...)`.
- `HealthResponse(BaseModel)` — форма ответа. FastAPI по ней проверяет ответ и сам строит документацию: при запущенном сервере откройте http://127.0.0.1:8000/docs.
- `status="ok"` — **именованный аргумент**. В JS обычно передают объект `{ status: "ok" }`.

### 3. Тест: `backend/tests/test_health.py`

```python
def test_health_returns_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
```

- pytest запускает все функции, имя которых начинается с `test_`.
- `assert` — «утверждаю, что это правда». Если нет, тест падает. В Jest это `expect(x).toBe(200)`.

### 4. Прокси: `frontend/vite.config.ts`

```ts
proxy: { '/api': 'http://127.0.0.1:8000' }
```

Фронтенд обращается к `/api/health`, а Vite в режиме разработки передаёт запрос в Python. Браузеру кажется, что всё на одном адресе, поэтому настройки CORS (разрешения между сайтами) пока не нужны.

## Почему так устроено

- **Бизнес-логика отдельно от FastAPI.** `api/` только принимает запросы. Расчёты и графы будут в своих модулях. Так их проще тестировать, а при необходимости API можно заменить.
- **Все настройки в `.env`, а не в коде.** Это основа «переноса на другую компанию»: для нового клиента меняются настройки и данные, код остаётся прежним.
- **Python закреплён как `3.12` без архитектуры.** Если записать `windows-x86_64`, GitHub Actions на Linux не найдёт такой Python. x64 задаётся один раз при создании `.venv`.

## Как проверить своими глазами (Git Bash в VS Code)

```bash
# Терминал 1 — бэкенд
cd backend
uv run uvicorn supplier_copilot.api.main:app --reload

# Терминал 2 — фронтенд
cd frontend
npm run dev
```

Откройте http://localhost:5173: «✅ Сервер работает». Остановите бэкенд (Ctrl+C в терминале 1) и обновите страницу: появится «❌ Сервер не отвечает». Это и проверяет второй тест фронтенда.

Тесты: `cd backend && uv run pytest`, `cd frontend && npm test`.

## Вопросы для самопроверки

1. Зачем проекту своё виртуальное окружение `.venv`? Почему оно не попадает в git, а `uv.lock` попадает?
2. Почему Python у нас x64, а не родной для ноутбука ARM64?
3. Что произойдёт, если в `.env` написать `GOOGLE_API_KEY=` и оставить пустым? Где это проверяет тест?
4. Как запрос со страницы доходит до Python? Назовите все «остановки».
5. Чем `pyproject.toml` похож на `package.json` и чем `@app.get(...)` похож на Express?
