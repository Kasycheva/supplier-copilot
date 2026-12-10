-- 008: опис вітрини agent.findings для агента.
-- Одна розбіжність може займати кілька рядків (по рядку на кожен уражений рядок накладної, наприклад ціни
-- нової редакції в усіх позиціях). Сума переплати стоїть на першому рядку, на решті — 0.
-- Тому кількість розбіжностей рахується за парами (вид, накладна), а не count(*). Додано вид vat_rate_wrong.

COMMENT ON VIEW agent.findings IS
    'Discrepancies found by reconciling invoices with contracts and receiving acts. overpayment is in company '
    'currency INCLUDING VAT. kind: price_above_contract, price_early, double_vat, vat_non_payer, vat_rate_wrong, '
    'discount_missing, arithmetic_error, non_contract_item, delivery_fee_wrong, duplicate, short_delivery, '
    'wrong_item, not_ordered, unexplained. One discrepancy may span several rows (one per affected invoice line); '
    'its overpayment is on the first row and the others carry 0, so sum(overpayment) is correct, and the number '
    'of discrepancies is count(DISTINCT (kind, invoice_number)), not count(*).';
