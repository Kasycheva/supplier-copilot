# Supplier Intelligence Copilot

AI-помічник із постачальників для мережі пекарень. Читає ті самі документи, що й бухгалтер (договори, накладні, акти), і показує, де компанія платить не за договором, що подорожчало й що змінилося в умовах постачальників. Не замінює облікову систему (ERP): це «другий погляд» на закупівлі.

**Публічна версія: https://supplier-copilot.vercel.app** (лише готові дані; приклади запитань відповідають одразу)

![Огляд закупівель](docs/screenshots/overview-ua.png)

> Усі компанії, люди й реквізити в проєкті вигадані, збіги випадкові. Реквізити в документах свідомо несправжні (нулі).

## Задача

Мережа пекарень із трьома об'єктами купує в шести постачальників: борошно, молочні продукти, цукор, упаковку, господарчі товари. За пів року це понад 460 накладних. Договори двічі змінювалися, ціни росли, а накладні приходять у PDF. Вручну ніхто не звіряє кожну накладну з договором, тому гроші тихо йдуть повз.

Проєкт відповідає на п'ять запитань:

1. **Що змінилося в новій редакції договору?** Порівняння за пунктами, а не за текстом: додано, прибрано, змінено, з оцінкою для покупця (🟢 вигідно, 🔴 невигідно, ⚪ нейтрально) і цитатами з обох редакцій.
2. **Що написано в накладній?** PDF або фото розпізнається, людина перевіряє й підтверджує, накладна потрапляє в базу. Різні написання товару зводяться до одного (довідник і синоніми).
3. **Де платимо не за договором?** Ціна вища за договірну, подвійний ПДВ, ПДВ від неплатника, незастосована знижка, зайва доставка, дубль накладної, недовіз, пересорт, хибна ставка ПДВ. Кожна розбіжність із сумою переплати й посиланням на пункт договору.
4. **Як рухаються ціни й витрати?** Динаміка цін, що подорожчало, витрати за об'єктами, категоріями й постачальниками, порівняння постачальників за ціною, яку реально платимо (з ПДВ).
5. **Запитання агентові** українською, англійською або норвезькою; відповідь із посиланням на пункт договору чи рядок накладної.

![Накладна з ПДВ за ставками](docs/screenshots/invoice-en.png)

## Що складного

| Складність | Як розв'язано |
|---|---|
| Розпізнавання накладних | Текстовий PDF розбирає код (швидко, точно, безкоштовно); фото, скани й незнайомі макети читає модель за суворою схемою. Результат завжди показується людині й підтверджується. |
| Нормалізація назв | Точний збіг із синонімом → схоже написання → модель вибирає лише з кандидатів → вирішує людина. Модель не може вигадати товар: її відповідь перевіряється за списком. |
| ПДВ | Ціна в договорі може бути без ПДВ, а в накладній з ним. Ставка залежить від товару (в Ірландії 0%, 13,5% і 23% в одній накладній). ПДВ, звірка й графіки рахуються кодом у `Decimal` і SQL, без моделі. |
| Безпека запитів агента до бази | Запит моделі розбирається на дерево (sqlglot): один `SELECT`, лише вітрини для агента, безпечні функції. Далі роль бази лише для читання з тайм-аутом і обмеженням рядків. |
| Довіра до відповідей | Кожне число у відповіді агента звіряється з даними. Невірного числа не буде: або відповідь виправляється, або позначається як неперевірена. |
| Текст документів як інструкції | Текст договорів і накладних вважається даними. Це явно сказано моделі в кожному запиті, а ефект перевірено запитанням-атакою. |

## Два клієнти, один код

Перенесення на іншу компанію зроблено зміною даних і налаштувань, без переписування логіки.

| | «Ваш хліб» | «Ember & Rye Bakehouse» |
|---|---|---|
| Країна, валюта | Україна, гривня | Ірландія, євро |
| Мова документів | українська | англійська |
| ПДВ | одна ставка 20% | 0%, 13,5%, 23% за товаром |
| Дані | `data/ua/` | `data/en/` |
| Закладені розбіжності | 18 випадків, 30 060,20 грн | 19 випадків, €860,30 |

Мова й країна клієнта живуть у мовному пакеті `data/lang/<мова>.yaml` (підписи документів, шаблони пунктів договору, формат чисел і дат, регулярні вирази розпізнавачів) і в `data/<набір>/` (профіль компанії, довідники, постачальники). Генератор документів і розпізнавачі читають той самий файл, тому не розходяться. Кожен набір має власну базу.

<table>
<tr>
<td><img src="docs/screenshots/overview-en.png" alt="Огляд, англійський набір"></td>
<td><img src="docs/screenshots/contracts-ua.png" alt="Порівняння редакцій договору"></td>
</tr>
</table>

## Як це працює

Схема, модулі й рішення: [docs/architecture.md](docs/architecture.md). Коротко:

- **Накладні**: граф LangGraph `розпізнати → нормалізувати → перевірити → пауза на підтвердження людиною → зберегти`. Пауза зберігається в Postgres, тому сервер можна перезапустити.
- **Договори**: розбір за пунктами, вектори змісту (pgvector) для пошуку, граф порівняння редакцій із перевіркою, що цитати є в документах, а числа в поясненні є в цитатах.
- **Звірка й аналітика**: за договором код будує «правильну» накладну; переплата = різниця з фактичною. Модель не бере участі.
- **Агент**: граф `план → SQL / пошук → відповідь → перевірка` з маршрутизацією між договорами, даними або обома.

## Інструменти

| Частина | Що використано |
|---|---|
| Бекенд | Python 3.12, uv, FastAPI, Pydantic |
| AI | LangChain, LangGraph, Gemini API (`gemini-3.5-flash-lite`, `gemini-embedding-2`); провайдер і модель змінюються в налаштуваннях |
| База | Postgres (Neon), pgvector, psycopg 3; ролі з мінімальними правами |
| Документи | pdfplumber (читання), fpdf2 + Noto Sans (генерація), Pillow (фото) |
| Безпека SQL | sqlglot |
| Інтерфейс | React 19, TypeScript, Vite, власні SVG-графіки |
| Якість | pytest, Vitest, Testing Library, ruff, oxlint, pip-audit, npm audit, gitleaks, GitHub Actions |

## Якість

| Що перевірено | «Ваш хліб» | «Ember & Rye» |
|---|---|---|
| Розпізнавання PDF-накладних | 466/466, 2 271/2 271 рядків | 466/466, 2 300/2 300 рядків |
| Розпізнавання фото моделлю (шапка; рядки) | 6/6; 5/6 | 6/6; 6/6 |
| Звірка з договором (суми до копійки) | 18/18 | 19/19 |
| Порівняння редакцій договорів | 31/31 | 39/39 |
| Еталонні запитання агентові | 15/15 | 17/17 |

Еталонні запитання й правильні відповіді пораховано з еталона генератора й SQL, а не агентом (`data/<набір>/questions.yaml`). Тести: 158 бекенду й 13 інтерфейсу. Безкоштовний ключ Gemini інколи відповідає 503 або 429, тому окремі запитання можуть тимчасово не відповісти; це не помилки агента.

## Безпека

- Ключі моделі й бази лише в `backend/.env` на сервері, у браузер не потрапляють. У репозиторії тільки `.env.example`; gitleaks перевіряє всю історію локально й у CI.
- Окрема роль бази для кожного завдання: застосунок, агент (лише читання вітрин), лічильники лімітів.
- SQL від моделі проходить три шари: перевірка дерева запиту, роль лише для читання з тайм-аутом, обмеження рядків. 22 тести атак.
- Публічна версія: завантаження документів вимкнено на сервері (не лише приховано в інтерфейсі), ліміт запитань на годину з однієї адреси (IP зберігається лише хешем), приклади запитань мають готові перевірені відповіді.

## Запуск

Потрібні: [uv](https://docs.astral.sh/uv/), Node.js 24, Git, безкоштовні обліковий запис [Neon](https://neon.com) і ключ Gemini API. Безкоштовний ключ Google використовує дані для покращення продуктів, тому працюйте лише з вигаданими документами, як у цьому репозиторії.

```bash
# 1. Налаштування: скопіюйте backend/.env.example у backend/.env і заповніть ключі й рядок підключення Neon

# 2. База й дані (один раз)
cd backend
uv sync
uv run python -X utf8 -m supplier_copilot.db setup                 # ролі, міграції, довідники
uv run python -X utf8 -m supplier_copilot.invoices load ua         # накладні й акти
uv run python -X utf8 -m supplier_copilot.contracts load ua        # договори й пошук за змістом
uv run python -X utf8 -m supplier_copilot.analytics reconcile ua   # звірка з договором

# 3. Бекенд (термінал 1)
uv run uvicorn supplier_copilot.api.main:app

# 4. Інтерфейс (термінал 2)
cd frontend
npm install
npm run dev
```

Відкрийте http://localhost:5173. Другий набір: у `backend/.env` задайте `DATASETS=["ua","en"]` і `DATASET_DATABASES={"en":"supplier_copilot_en"}`, потім виконайте ті самі кроки: `db setup --dataset en`, а в командах завантаження `en` замість `ua`. Подробиці про базу: [docs/design/02-database.md](docs/design/02-database.md).

На Windows ARM64 перед першим `uv sync` створіть оточення на x64: `uv venv --python cpython-3.12-windows-x86_64-none`.

**Режим публічної версії**: `ENVIRONMENT=demo ALLOW_UPLOADS=false`. Кнопка «Хочу так на моїх документах» з'являється, коли задано `CONTACT_URL`.

**Розгортання на Vercel**: фронтенд збирається з `frontend/`, FastAPI працює як функція (`api/index.py`, залежності з `requirements.txt`, регіон Франкфурт біля бази). У проєкті Vercel задаються змінні `ENVIRONMENT=demo`, `ALLOW_UPLOADS=false`, `DATASET`, `DATASETS`, `DATASET_DATABASES`, `RATE_LIMIT_SALT`, `GOOGLE_API_KEY`, `CONTACT_URL` і три рядки підключення ролей `DATABASE_URL_APP`, `DATABASE_URL_AGENT`, `DATABASE_URL_LIMITS` (рядки власника бази на сервер не передаються). Після зміни залежностей: `cd backend && uv export --frozen --no-dev --no-hashes --no-emit-project -o ../requirements.txt`.

**Власні документи**: за замовчуванням завантаження ввімкнено. Накладну (PDF, фото) і договір (PDF) можна завантажити на екранах «Накладні» й «Договори».

**Перегенерація даних**: `uv run python -X utf8 -m supplier_copilot.datagen ua`. Результат відтворюваний: фіксоване зерно випадкових чисел, байт у байт той самий.

## Перевірки

```bash
cd backend && uv run pytest && uv run ruff check . && uv run python -X utf8 -m supplier_copilot.agent eval ua
cd frontend && npm test && npm run lint && npm run build
```

## Структура репозиторію

| Папка | Що там |
|---|---|
| `backend/` | Python: API, графи, звірка, генератор документів, міграції, тести |
| `frontend/` | React + TypeScript: п'ять екранів, UA/EN |
| `data/` | Набори даних (`ua`, `en`), мовні пакети (`lang`), згенеровані PDF і еталон |
| `docs/` | [Архітектура й інструменти](docs/architecture.md), [хід робіт](docs/PROGRESS.md), специфікації [даних](docs/design/01-data.md) і [бази](docs/design/02-database.md) |

## Ліцензія

[MIT](LICENSE): код можна вільно використовувати, змінювати й поширювати зі збереженням примітки про авторство.

---

## English summary

**Supplier Intelligence Copilot** is an AI assistant for a bakery chain's purchasing. It reads the same documents an accountant does (supply agreements, invoices, receiving reports) and shows where the company pays more than the contract says, what got more expensive and what changed in suppliers' terms. It does not replace the ERP: it is a second pair of eyes on purchasing. All companies, people and particulars are fictional.

**What it does**

1. **Compares agreement versions clause by clause**, not as plain text: added, removed, changed, each rated for the buyer (🟢 favourable, 🔴 unfavourable, ⚪ neutral) with quotes from both versions. The model's explanations are checked: every quote must exist in the documents and every number in the explanation must appear in the quotes.
2. **Reads invoices** (PDF by code, photos and scans by the model), shows the result to a person, saves only after confirmation. Different spellings of a product map to one catalogue item.
3. **Reconciles invoices with agreements**: price above contract, double VAT, VAT charged by an unregistered supplier, missed discount, unjustified delivery charge, duplicate invoice, short delivery, substitution, wrong VAT rate. Each finding has an overpayment amount and a link to the clause. VAT, reconciliation and charts are plain code and SQL, no model.
4. **Analytics**: price trends, spend by location, category and supplier, supplier comparison on the price actually paid.
5. **Ask the agent** in Ukrainian, English or Norwegian; answers cite the agreement clause or invoice line. Agent SQL is parsed into a tree (one `SELECT`, agent views only), run under a read-only database role with a timeout and row limit, and every number in an answer is checked against the data.

**Two clients, one code base.** The same code serves a Ukrainian chain (UAH, single 20% VAT rate, documents in Ukrainian) and an Irish bakehouse (EUR, 0% / 13.5% / 23% VAT depending on the item, documents in English). Everything that depends on language and country lives in a language pack (`data/lang/<language>.yaml`) and a dataset (`data/<dataset>/`); each dataset has its own database. Tests and reference answers: invoice recognition 466/466 for both datasets, reconciliation 18/18 and 19/19 findings to the cent, agreement comparison 31/31 and 39/39 changes, reference agent questions 15/15 and 17/17.

**Stack.** Python 3.12, FastAPI, LangChain and LangGraph with the Gemini API, Postgres (Neon) with pgvector, React 19 + TypeScript (Vite), pytest/Vitest, GitHub Actions, gitleaks. See [docs/architecture.md](docs/architecture.md).

**Run locally.** Install [uv](https://docs.astral.sh/uv/) and Node.js 24, copy `backend/.env.example` to `backend/.env` and fill in a Neon connection string and a Gemini API key, then follow the commands in the "Запуск" section above (`db setup`, `invoices load`, `contracts load`, `analytics reconcile`, then `uvicorn` and `npm run dev`). Use only fictional documents with a free Gemini key: Google may use free-tier data to improve its products.

**Public version.** Run with `ENVIRONMENT=demo ALLOW_UPLOADS=false`: uploads are disabled on the server, questions are rate-limited, and the one-click example questions return pre-verified answers without calling the model.

Licensed under the [MIT License](LICENSE).
