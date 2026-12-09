-- 004: завантаження накладних (етап 3).
-- graph — таблиці LangGraph для збереження пауз графа (їх створює PostgresSaver.setup(), крок `checkpoints`).
-- documents.content — сам файл: на Vercel немає постійного диска, тому файл зберігається в базі.

CREATE SCHEMA IF NOT EXISTS graph;

GRANT USAGE ON SCHEMA graph TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA graph GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sc_app;
-- LangGraph звертається до своїх таблиць без імені схеми: знаходимо їх через search_path ролі
ALTER ROLE sc_app SET search_path = graph, public;

ALTER TABLE core.documents ADD COLUMN content bytea;
ALTER TABLE core.documents ADD COLUMN mime_type text;

-- Звідки взявся рядок: як зіставили написання з товаром
ALTER TABLE core.invoice_lines ADD COLUMN match_method text
    CHECK (match_method IN ('exact', 'fuzzy', 'llm', 'human'));
