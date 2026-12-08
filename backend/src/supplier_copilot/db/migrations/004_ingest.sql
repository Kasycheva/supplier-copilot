-- 004: загрузка накладных (этап 3).
-- graph — таблицы LangGraph для сохранения пауз графа (их создаёт PostgresSaver.setup(), шаг `checkpoints`).
-- documents.content — сам файл: на Vercel нет постоянного диска, поэтому файл хранится в базе.

CREATE SCHEMA IF NOT EXISTS graph;

GRANT USAGE ON SCHEMA graph TO sc_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA graph GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sc_app;
-- LangGraph обращается к своим таблицам без имени схемы: находим их через search_path роли
ALTER ROLE sc_app SET search_path = graph, public;

ALTER TABLE core.documents ADD COLUMN content bytea;
ALTER TABLE core.documents ADD COLUMN mime_type text;

-- Откуда взялась строка: как сопоставили написание с товаром
ALTER TABLE core.invoice_lines ADD COLUMN match_method text
    CHECK (match_method IN ('exact', 'fuzzy', 'llm', 'human'));
