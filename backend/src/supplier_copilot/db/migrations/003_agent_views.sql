-- 003: витрины (представления) для агента. Агент видит только их, без доступа к таблицам core.
-- Комментарии на английском: их читает модель, чтобы понять, какие данные где лежат.
-- В витринах только подтверждённые человеком накладные (status = 'confirmed').

CREATE VIEW agent.locations AS
SELECT code AS location_code, name AS location_name, address
FROM core.locations;
COMMENT ON VIEW agent.locations IS 'Bakery locations (each has a production workshop and a shop).';

CREATE VIEW agent.suppliers AS
SELECT code AS supplier_code, name AS supplier_name, vat_payer
FROM core.suppliers;
COMMENT ON VIEW agent.suppliers IS 'Suppliers. vat_payer = false means the supplier must not charge VAT.';

CREATE VIEW agent.products AS
SELECT p.code AS product_code, p.name AS product_name, p.unit,
       g.code AS group_code, g.name AS group_name,
       c.code AS category_code, c.name AS category_name
FROM core.products p
JOIN core.product_groups g ON g.id = p.group_id
JOIN core.categories c ON c.id = g.category_id;
COMMENT ON VIEW agent.products IS
    'Product catalog with group and category. category_code: RAW (raw materials), PACK (packaging), '
    'HOUSE (household goods), CONSUM (production consumables).';

CREATE VIEW agent.product_synonyms AS
SELECT p.code AS product_code, s.synonym, sup.code AS supplier_code
FROM core.product_synonyms s
JOIN core.products p ON p.id = s.product_id
LEFT JOIN core.suppliers sup ON sup.id = s.supplier_id;
COMMENT ON VIEW agent.product_synonyms IS
    'Alternative product names as written in documents. supplier_code NULL = common spelling.';

CREATE VIEW agent.contracts AS
SELECT s.code AS supplier_code, c.number AS contract_number, c.version,
       c.signed_on, c.effective_from, c.effective_to, c.prices_include_vat
FROM core.contracts c
JOIN core.suppliers s ON s.id = c.supplier_id;
COMMENT ON VIEW agent.contracts IS
    'Supply contract versions. A version applies to deliveries from effective_from to effective_to (NULL = still valid).';

CREATE VIEW agent.contract_prices AS
SELECT s.code AS supplier_code, c.number AS contract_number, c.version,
       c.effective_from, c.effective_to, c.prices_include_vat,
       p.code AS product_code, p.name AS product_name, cp.supplier_name, cp.price
FROM core.contract_prices cp
JOIN core.contracts c ON c.id = cp.contract_id
JOIN core.suppliers s ON s.id = c.supplier_id
JOIN core.products p ON p.id = cp.product_id;
COMMENT ON VIEW agent.contract_prices IS
    'Agreed prices per contract version. If prices_include_vat is true, price already includes VAT.';

CREATE VIEW agent.price_notices AS
SELECT s.code AS supplier_code, p.code AS product_code, p.name AS product_name,
       n.notice_date, n.effective_from, n.new_price
FROM core.price_notices n
JOIN core.suppliers s ON s.id = n.supplier_id
JOIN core.products p ON p.id = n.product_id;
COMMENT ON VIEW agent.price_notices IS 'Written supplier notices of price changes allowed by the contract.';

CREATE VIEW agent.invoices AS
SELECT i.id AS invoice_id, i.number AS invoice_number, i.invoice_date,
       s.code AS supplier_code, s.name AS supplier_name,
       l.code AS location_code, l.name AS location_name,
       c.number AS contract_number, c.version AS contract_version,
       i.subtotal, i.vat, i.total, i.vat_shown
FROM core.invoices i
JOIN core.suppliers s ON s.id = i.supplier_id
JOIN core.locations l ON l.id = i.location_id
LEFT JOIN core.contracts c ON c.id = i.contract_id
WHERE i.status = 'confirmed';
COMMENT ON VIEW agent.invoices IS
    'Confirmed invoices (headers). subtotal is without VAT, total includes VAT. Amounts in company currency.';

CREATE VIEW agent.invoice_lines AS
SELECT i.id AS invoice_id, i.number AS invoice_number, i.invoice_date,
       s.code AS supplier_code, s.name AS supplier_name,
       l.code AS location_code, l.name AS location_name,
       il.line_no, il.kind, il.written_name,
       p.code AS product_code, p.name AS product_name,
       g.name AS group_name, cat.code AS category_code, cat.name AS category_name,
       il.unit, il.qty, il.price, il.amount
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
    'kind: goods, discount (negative amount) or delivery. product_code NULL = product not recognized.';

CREATE VIEW agent.act_lines AS
SELECT a.number AS act_number, a.act_date,
       i.number AS invoice_number,
       s.code AS supplier_code, l.code AS location_code,
       al.line_no, al.written_name, p.code AS product_code,
       al.unit, al.invoiced_qty, al.actual_qty, al.actual_qty - al.invoiced_qty AS difference, al.note
FROM core.act_lines al
JOIN core.acts a ON a.id = al.act_id
LEFT JOIN core.invoices i ON i.id = a.invoice_id
JOIN core.suppliers s ON s.id = a.supplier_id
JOIN core.locations l ON l.id = a.location_id
LEFT JOIN core.products p ON p.id = al.product_id;
COMMENT ON VIEW agent.act_lines IS
    'Receiving discrepancy reports: what the invoice said vs what was actually received (short delivery, wrong item, not ordered).';

CREATE VIEW agent.purchase_order_lines AS
SELECT o.number AS order_number, o.order_date, o.delivery_date,
       s.code AS supplier_code, l.code AS location_code,
       ol.line_no, p.code AS product_code, p.name AS product_name, ol.qty
FROM core.purchase_order_lines ol
JOIN core.purchase_orders o ON o.id = ol.order_id
JOIN core.suppliers s ON s.id = o.supplier_id
JOIN core.locations l ON l.id = o.location_id
JOIN core.products p ON p.id = ol.product_id;
COMMENT ON VIEW agent.purchase_order_lines IS 'Purchase orders sent to suppliers (what was ordered).';
