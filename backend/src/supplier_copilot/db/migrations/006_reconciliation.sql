-- 006: звірка накладних із договором (етап 6).

-- Умови договору у вигляді чисел (витягуються з пунктів): строк оплати, доставка, знижка, мінімальне замовлення
ALTER TABLE core.contracts ADD COLUMN terms jsonb;

-- Знайдені розбіжності. Перераховуються повністю командою reconcile (кодом, без моделі).
CREATE TABLE core.findings (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL,          -- price_above_contract, double_vat, duplicate, short_delivery…
    invoice_id   integer NOT NULL REFERENCES core.invoices (id) ON DELETE CASCADE,
    line_no      smallint,               -- рядок накладної; NULL — уся накладна
    act_id       integer REFERENCES core.acts (id),
    contract_id  integer REFERENCES core.contracts (id),
    clause_no    text,                   -- пункт договору, на який спирається висновок
    expected     text NOT NULL,          -- як має бути за договором / актом
    actual       text NOT NULL,          -- як у накладній
    overpayment  numeric(14, 2) NOT NULL, -- переплата з ПДВ
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX findings_invoice_idx ON core.findings (invoice_id);

CREATE VIEW agent.findings AS
SELECT f.kind, i.number AS invoice_number, i.invoice_date, s.code AS supplier_code, s.name AS supplier_name,
       l.code AS location_code, l.name AS location_name, f.line_no, a.number AS act_number,
       c.number AS contract_number, c.version AS contract_version, f.clause_no,
       f.expected, f.actual, f.overpayment
FROM core.findings f
JOIN core.invoices i ON i.id = f.invoice_id
JOIN core.suppliers s ON s.id = i.supplier_id
JOIN core.locations l ON l.id = i.location_id
LEFT JOIN core.acts a ON a.id = f.act_id
LEFT JOIN core.contracts c ON c.id = f.contract_id;
COMMENT ON VIEW agent.findings IS
    'Discrepancies found by reconciling invoices with contracts and receiving acts. overpayment is in company '
    'currency INCLUDING VAT. kind: price_above_contract, price_early, double_vat, vat_non_payer, discount_missing, '
    'arithmetic_error, non_contract_item, delivery_fee_wrong, duplicate, short_delivery, wrong_item, not_ordered.';
