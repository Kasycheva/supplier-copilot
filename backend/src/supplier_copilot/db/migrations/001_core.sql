-- 001: схеми й таблиці даних.
-- core    — дані (довідники, договори, заявки, накладні, акти)
-- agent   — лише представлення для агента (міграція 003)
-- service — службове: лічильники лімітів запитів

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS agent;
CREATE SCHEMA IF NOT EXISTS service;
CREATE EXTENSION IF NOT EXISTS vector;  -- пошук за змістом (етап 4)

-- ---------- Довідники ----------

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
    doc_prefix text NOT NULL,           -- префікс номерів накладних: ЗО, ВФ...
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
    name     text NOT NULL,             -- еталонна назва
    unit     text NOT NULL,
    group_id smallint NOT NULL REFERENCES core.product_groups (id)
);

-- Як товар пишуть у документах. supplier_id = NULL: спільне написання, інакше — написання конкретного постачальника.
CREATE TABLE core.product_synonyms (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id  integer NOT NULL REFERENCES core.products (id) ON DELETE CASCADE,
    supplier_id smallint REFERENCES core.suppliers (id),
    synonym     text NOT NULL,
    synonym_key text GENERATED ALWAYS AS (lower(regexp_replace(synonym, '\s+', ' ', 'g'))) STORED,
    UNIQUE NULLS NOT DISTINCT (product_id, supplier_id, synonym)
);
CREATE INDEX product_synonyms_key_idx ON core.product_synonyms (synonym_key);

-- ---------- Договори (заповнюються на етапі 4) ----------

CREATE TABLE core.documents (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text NOT NULL CHECK (kind IN ('contract', 'invoice', 'act', 'letter', 'photo')),
    file_name   text NOT NULL,
    sha256      text NOT NULL UNIQUE,   -- відбиток файлу: той самий файл двічі не завантажиться
    uploaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.contracts (
    id                 integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier_id        smallint NOT NULL REFERENCES core.suppliers (id),
    number             text NOT NULL,
    version            smallint NOT NULL,           -- редакція: 1, 2...
    signed_on          date NOT NULL,
    effective_from     date NOT NULL,
    effective_to       date,                        -- NULL = чинна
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
    -- колонку embedding (vector) буде додано на етапі 4, коли буде обрано модель ембедингів
);

CREATE TABLE core.contract_prices (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    contract_id   integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    product_id    integer NOT NULL REFERENCES core.products (id),
    supplier_name text NOT NULL,                    -- як написано в специфікації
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

-- ---------- Заявки (закладено на майбутнє) ----------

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

-- ---------- Накладні (заповнюються на етапі 3) ----------

-- Унікальності за номером немає навмисно: дубль накладної — одна з розбіжностей, її треба знайти, а не заборонити.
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
    vat_shown    boolean NOT NULL,              -- чи вказано ПДВ у документі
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
    written_name text NOT NULL,                 -- як написано в накладній
    product_id   integer REFERENCES core.products (id),  -- після нормалізації; NULL = не розпізнано
    unit         text NOT NULL,
    qty          numeric(12, 3) NOT NULL,
    price        numeric(12, 2) NOT NULL,       -- без ПДВ
    amount       numeric(14, 2) NOT NULL,       -- як надруковано
    UNIQUE (invoice_id, line_no)
);
CREATE INDEX invoice_lines_product_idx ON core.invoice_lines (product_id);

-- ---------- Акти про розбіжності ----------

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

-- ---------- Службове ----------

CREATE TABLE service.rate_limits (
    client_key   text NOT NULL,                 -- хеш IP або сесії, а не сама IP
    window_start timestamptz NOT NULL,
    requests     integer NOT NULL DEFAULT 0,
    PRIMARY KEY (client_key, window_start)
);
