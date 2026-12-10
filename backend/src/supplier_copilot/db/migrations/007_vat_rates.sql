-- 007: ставка ПДВ на рівні товару й рядка накладної.
-- В Україні одна ставка на все (20%), а, наприклад, в Ірландії борошно — 0%, круасани — 13,5%, упаковка — 23%.
-- Ставку товару задають довідники (data/<набір>/catalog.yaml); її записує крок seed.

ALTER TABLE core.products ADD COLUMN vat_rate numeric(5, 2) CHECK (vat_rate >= 0);
COMMENT ON COLUMN core.products.vat_rate IS 'Ставка ПДВ товару, %';

-- Ставка рядка: як надрукована в накладній (колонка ставки), інакше — ставка товару або основна ставка компанії
ALTER TABLE core.invoice_lines ADD COLUMN vat_rate numeric(5, 2) CHECK (vat_rate >= 0);
COMMENT ON COLUMN core.invoice_lines.vat_rate IS 'Ставка ПДВ рядка, %';

CREATE OR REPLACE VIEW agent.products AS
SELECT p.code AS product_code, p.name AS product_name, p.unit,
       g.code AS group_code, g.name AS group_name,
       c.code AS category_code, c.name AS category_name,
       p.vat_rate
FROM core.products p
JOIN core.product_groups g ON g.id = p.group_id
JOIN core.categories c ON c.id = g.category_id;
COMMENT ON VIEW agent.products IS
    'Product catalog with group and category. category_code: RAW (raw materials), PACK (packaging), '
    'HOUSE (household goods), CONSUM (production consumables). vat_rate: VAT rate of the product, %.';

CREATE OR REPLACE VIEW agent.invoice_lines AS
SELECT i.id AS invoice_id, i.number AS invoice_number, i.invoice_date,
       s.code AS supplier_code, s.name AS supplier_name,
       l.code AS location_code, l.name AS location_name,
       il.line_no, il.kind, il.written_name,
       p.code AS product_code, p.name AS product_name,
       g.name AS group_name, cat.code AS category_code, cat.name AS category_name,
       il.unit, il.qty, il.price, il.amount,
       il.vat_rate
FROM core.invoice_lines il
JOIN core.invoices i ON i.id = il.invoice_id
JOIN core.suppliers s ON s.id = i.supplier_id
JOIN core.locations l ON l.id = i.location_id
LEFT JOIN core.products p ON p.id = il.product_id
LEFT JOIN core.product_groups g ON g.id = p.group_id
LEFT JOIN core.categories cat ON cat.id = g.category_id
WHERE i.status = 'confirmed';
COMMENT ON VIEW agent.invoice_lines IS
    'Lines of confirmed invoices with product, group and category. price and amount are without VAT. '
    'kind: goods, discount (negative amount) or delivery. product_code NULL = product not recognized. '
    'vat_rate: VAT rate of the line, %; VAT is charged only if the supplier is a VAT payer '
    '(amount with VAT = amount * (1 + vat_rate / 100)).';
