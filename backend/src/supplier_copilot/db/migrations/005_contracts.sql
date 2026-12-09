-- 005: договори (етап 4): пошук за змістом і результати порівняння редакцій.

-- Відбиток змісту пункту (ембединг). 768 чисел — рекомендований розмір gemini-embedding-2.
-- embedding_model — якою моделлю пораховано: у разі зміни моделі відбитки перераховуються (простори несумісні).
ALTER TABLE core.contract_clauses ADD COLUMN embedding vector(768);
ALTER TABLE core.contract_clauses ADD COLUMN embedding_model text;
CREATE INDEX contract_clauses_embedding_idx ON core.contract_clauses USING hnsw (embedding vector_cosine_ops);

-- Як у специфікації вказано ціну: з ПДВ чи без
ALTER TABLE core.contracts ADD COLUMN redaction_date date;   -- дата редакції (NULL у першої)

-- Готовий результат порівняння двох редакцій (у публічній версії — миттєва відповідь без виклику моделі)
CREATE TABLE core.contract_comparisons (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    old_contract_id integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    new_contract_id integer NOT NULL REFERENCES core.contracts (id) ON DELETE CASCADE,
    result          jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (old_contract_id, new_contract_id)
);

-- Вітрина для агента: пункти договорів (без відбитків — пошук за змістом агент викликає окремим інструментом)
CREATE VIEW agent.contract_clauses AS
SELECT s.code AS supplier_code, s.name AS supplier_name, c.number AS contract_number, c.version,
       c.effective_from, c.effective_to, cl.clause_no, cl.section, cl.body
FROM core.contract_clauses cl
JOIN core.contracts c ON c.id = cl.contract_id
JOIN core.suppliers s ON s.id = c.supplier_id;
COMMENT ON VIEW agent.contract_clauses IS
    'Contract clauses by version. Cite as: contract_number, version, clause_no. '
    'The version is valid from effective_from to effective_to (NULL = still valid).';
