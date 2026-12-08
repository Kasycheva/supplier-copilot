-- 001: схемы и таблицы данных.
-- core    — данные (справочники, договоры, заявки, накладные, акты)
-- agent   — только представления для агента (миграция 003)
-- service — служебное: счётчики лимитов демо

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS agent;
CREATE SCHEMA IF NOT EXISTS service;
CREATE EXTENSION IF NOT EXISTS vector;  -- поиск по смыслу (этап 4)

-- ---------- Справочники ----------

CREATE TABLE core.locations (
    id      smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code    text NOT NULL UNIQUE,
    name    text NOT NULL,
    address text NOT NULL
);

CREATE TABLE core.suppliers (
    id         smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code       text NOT NULL UNIQUE,
    name       text NOT NULL,
    doc_prefix text NOT NULL,           -- префикс номеров накладных: ЗО, ВФ...
    vat_payer  boolean NOT NULL,        -- платник ПДВ
    edrpou     text,
    iban       text,
    address    text
);

CREATE TABLE core.categories (
    id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code text NOT NULL UNIQUE,
    name text NOT NULL                  -- Сировина, Упаковка...
);

CREATE TABLE core.product_groups (
    id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,
    name        text NOT NULL,          -- Борошно і крупи...
    category_id smallint NOT NULL REFERENCES core.categories (id)
);

CREATE TABLE core.products (
    id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code     text NOT NULL UNIQUE,
    name     text NOT NULL,             -- эталонное название
    unit     text NOT NULL,
    group_id smallint NOT NULL REFERENCES core.product_groups (id)
);

-- Как товар пишут в документах. supplier_id = NULL: общее написание, иначе — написание конкретного поставщика.
CREATE TABLE core.product_synonyms (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id  integer NOT NULL REFERENCES core.products (id) ON DELETE CASCADE,
    supplier_id smallint REFERENCES core.suppliers (id),
    synonym     text NOT NULL,
    synonym_key text GENERATED ALWAYS AS (lower(regexp_replace(synonym, '\s+', ' ', 'g'))) STORED,
    UNIQUE NULLS NOT DISTINCT (product_id, supplier_id, synonym)
);
CREATE INDEX product_synonyms_key_idx ON core.product_synonyms (synonym_key);

-- ---------- Договоры (заполняются на этапе 4) ----------

CREATE TABLE core.documents (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text NOT NULL CHECK (kind IN ('contract', 'invoice', 'act', 'letter', 'photo')),
    file_name   text NOT NULL,
    sha256      text NOT NULL UNIQUE,   -- отпечаток файла: тот же файл дважды не загрузится
    uploaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.contracts (
    id                 integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier_id        smallint NOT NULL REFERENCES core.suppliers (id),
    number             text NOT NULL,
    version            smallint NOT NULL,           -- редакция: 1, 2...
    signed_on          date NOT NULL,
    effective_from     date NOT NULL,
    effective_to       date,                        -- NULL = действует
    prices_include_vat boolean NOT NULL,
    document_id        integer REFERENCES core.documents (id),
    UNIQUE (supplier_id, number, version)
);

CREATE TABLE core.contract_clauses (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    contract_id integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    clause_no   text NOT NULL,                      -- «3.1»
    section     text NOT NULL,                      -- «Порядок розрахунків»
    body        text NOT NULL,
    UNIQUE (contract_id, clause_no)
    -- колонка embedding (vector) добавится на этапе 4, когда будет выбрана модель эмбеддингов
);

CREATE TABLE core.contract_prices (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    contract_id   integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    product_id    integer NOT NULL REFERENCES core.products (id),
    supplier_name text NOT NULL,                    -- как написано в спецификации
    price         numeric(12, 2) NOT NULL CHECK (price >= 0),
    UNIQUE (contract_id, product_id)
);

CREATE TABLE core.price_notices (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier_id    smallint NOT NULL REFERENCES core.suppliers (id),
    product_id     integer NOT NULL REFERENCES core.products (id),
    notice_date    date NOT NULL,
    effective_from date NOT NULL,
    new_price      numeric(12, 2) NOT NULL,
    document_id    integer REFERENCES core.documents (id)
);

-- ---------- Заявки (заложено на будущее) ----------

CREATE TABLE core.purchase_orders (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    number        text NOT NULL,
    supplier_id   smallint NOT NULL REFERENCES core.suppliers (id),
    location_id   smallint NOT NULL REFERENCES core.locations (id),
    order_date    date NOT NULL,
    delivery_date date,
    UNIQUE (supplier_id, number)
);

CREATE TABLE core.purchase_order_lines (
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id   integer NOT NULL REFERENCES core.purchase_orders (id) ON DELETE CASCADE,
    line_no    smallint NOT NULL,
    product_id integer NOT NULL REFERENCES core.products (id),
    qty        numeric(12, 3) NOT NULL CHECK (qty > 0),
    UNIQUE (order_id, line_no)
);

-- ---------- Накладные (заполняются на этапе 3) ----------

-- Уникальности по номеру нет намеренно: дубль накладной — одно из расхождений, его надо найти, а не запретить.
CREATE TABLE core.invoices (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    number       text NOT NULL,
    invoice_date date NOT NULL,
    supplier_id  smallint NOT NULL REFERENCES core.suppliers (id),
    location_id  smallint NOT NULL REFERENCES core.locations (id),
    contract_id  integer REFERENCES core.contracts (id),
    order_id     integer REFERENCES core.purchase_orders (id),
    document_id  integer REFERENCES core.documents (id),
    subtotal     numeric(14, 2) NOT NULL,       -- без ПДВ
    vat          numeric(14, 2) NOT NULL,
    total        numeric(14, 2) NOT NULL,
    vat_shown    boolean NOT NULL,              -- указан ли ПДВ в документе
    status       text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'confirmed', 'rejected')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    confirmed_at timestamptz
);
CREATE INDEX invoices_supplier_number_idx ON core.invoices (supplier_id, number);
CREATE INDEX invoices_date_idx ON core.invoices (invoice_date);

CREATE TABLE core.invoice_lines (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id   integer NOT NULL REFERENCES core.invoices (id) ON DELETE CASCADE,
    line_no      smallint NOT NULL,
    kind         text NOT NULL DEFAULT 'goods' CHECK (kind IN ('goods', 'discount', 'delivery')),
    written_name text NOT NULL,                 -- как написано в накладной
    product_id   integer REFERENCES core.products (id),  -- после нормализации; NULL = не распознан
    unit         text NOT NULL,
    qty          numeric(12, 3) NOT NULL,
    price        numeric(12, 2) NOT NULL,       -- без ПДВ
    amount       numeric(14, 2) NOT NULL,       -- как напечатано
    UNIQUE (invoice_id, line_no)
);
CREATE INDEX invoice_lines_product_idx ON core.invoice_lines (product_id);

-- ---------- Акты о расхождениях ----------

CREATE TABLE core.acts (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    number      text NOT NULL,
    act_date    date NOT NULL,
    invoice_id  integer REFERENCES core.invoices (id),
    supplier_id smallint NOT NULL REFERENCES core.suppliers (id),
    location_id smallint NOT NULL REFERENCES core.locations (id),
    document_id integer REFERENCES core.documents (id)
);

CREATE TABLE core.act_lines (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    act_id       integer NOT NULL REFERENCES core.acts (id) ON DELETE CASCADE,
    line_no      smallint NOT NULL,
    written_name text NOT NULL,
    product_id   integer REFERENCES core.products (id),
    unit         text NOT NULL,
    invoiced_qty numeric(12, 3) NOT NULL,
    actual_qty   numeric(12, 3) NOT NULL,
    note         text,
    UNIQUE (act_id, line_no)
);

-- ---------- Служебное ----------

CREATE TABLE service.rate_limits (
    client_key   text NOT NULL,                 -- хеш IP или сессии, не сам IP
    window_start timestamptz NOT NULL,
    requests     integer NOT NULL DEFAULT 0,
    PRIMARY KEY (client_key, window_start)
);
