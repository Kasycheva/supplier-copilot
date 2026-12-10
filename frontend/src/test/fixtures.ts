// Підміна fetch для тестів: відповіді за адресою. Тести не звертаються до справжнього сервера.
import { vi } from 'vitest'

export type Routes = Record<string, unknown | ((init?: RequestInit) => Response)>

export function mockFetch(routes: Routes) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const key = Object.keys(routes)
      .sort((a, b) => b.length - a.length)
      .find((k) => url.startsWith(k))
    if (!key) return new Response(JSON.stringify({ detail: `no mock for ${url}` }), { status: 404 })
    const value = routes[key]
    return typeof value === 'function' ? (value as (i?: RequestInit) => Response)(init) : new Response(JSON.stringify(value))
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

export const config = {
  environment: 'demo', allow_uploads: false, contact_url: null, dataset: 'ua', company: 'Ваш хліб', language: 'uk',
  currency: 'UAH', currency_symbol: 'грн', vat_rate: '20', vat_by_line: false,
  datasets: [
    { code: 'ua', company: 'Ваш хліб', language: 'uk', currency: 'UAH' },
    { code: 'en', company: 'Ember & Rye', language: 'en', currency: 'EUR' },
  ],
}

export const configEn = {
  ...config, dataset: 'en', company: 'Ember & Rye', language: 'en', currency: 'EUR', currency_symbol: '€', vat_rate: '23',
  vat_by_line: true,
}

export const examples = ['Який строк оплати зараз у договорі із Зерновим Обрієм?', 'Which supplier is not a VAT payer?']

export const overview = {
  invoices: 466,
  purchases_total: '5782145.44',
  period: { from: '2026-01-01', to: '2026-06-30' },
  under_question: '30060.20',
  findings_by_kind: [
    { kind: 'double_vat', cases: 3, overpayment: '10689.60' },
    { kind: 'duplicate', cases: 1, overpayment: '6660.00' },
  ],
  findings_by_supplier: [],
  price_changes: [
    { product_code: 'BOX-CAKE', product_name: 'Коробка для торта 30×30 см', group_name: 'Коробки', first_month: '2026-01-01',
      last_month: '2026-06-01', first_price: '18.50', last_price: '20.50', change_pct: '10.8' },
  ],
  contract_changes: [{ supplier_code: 'VF', supplier_name: 'ТОВ «Вершкова Ферма»', good: 1, bad: 7, neutral: 0 }],
}

export const findings = [
  { id: 1, kind: 'duplicate', invoice_number: 'ЧЗ-00014', invoice_date: '2026-03-05', supplier_code: 'CZ',
    supplier_name: 'ТОВ «Чиста Зміна»', location_name: 'Ваш Хліб Дніпровський', line_no: null, act_number: null,
    contract_number: null, contract_version: null, clause_no: null, expected: 'вже отримана', actual: 'вдруге',
    overpayment: '6660.00', invoice_document_id: 10, act_document_id: null, contract_document_id: null },
]

export const spend = [
  { month: '2026-01-01', name: 'Ваш Хліб Центральний', amount: '252150.00' },
  { month: '2026-02-01', name: 'Ваш Хліб Центральний', amount: '240000.00' },
]
