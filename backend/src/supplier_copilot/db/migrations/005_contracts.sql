-- 005: договоры (этап 4): поиск по смыслу и результаты сравнения редакций.

-- Отпечаток смысла пункта (эмбеддинг). 768 чисел — рекомендованный размер gemini-embedding-2.
-- embedding_model — какой моделью посчитан: при смене модели отпечатки пересчитываются (пространства несовместимы).
ALTER TABLE core.contract_clauses ADD COLUMN embedding vector(768);
ALTER TABLE core.contract_clauses ADD COLUMN embedding_model text;
CREATE INDEX contract_clauses_embedding_idx ON core.contract_clauses USING hnsw (embedding vector_cosine_ops);

-- Как в спецификации указана цена: с ПДВ или без
ALTER TABLE core.contracts ADD COLUMN redaction_date date;   -- дата редакции (NULL у первой)

-- Готовый результат сравнения двух редакций (для демо — мгновенный ответ без вызова модели)
CREATE TABLE core.contract_comparisons (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    old_contract_id integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    new_contract_id integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    result          jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (old_contract_id, new_contract_id)
);

-- Витрина для агента: пункты договоров (без отпечатков — поиск по смыслу агент вызывает отдельным инструментом)
CREATE VIEW agent.contract_clauses AS
SELECT s.code AS supplier_code, s.name AS supplier_name, c.number AS contract_number, c.version,
       c.effective_from, c.effective_to, cl.clause_no, cl.section, cl.body
FROM core.contract_clauses cl
JOIN core.contracts c ON c.id = cl.contract_id
JOIN core.suppliers s ON s.id = c.supplier_id;
COMMENT ON VIEW agent.contract_clauses IS
    'Contract clauses by version. Cite as: contract_number, version, clause_no. '
    'The version is valid from effective_from to effective_to (NULL = still valid).';
