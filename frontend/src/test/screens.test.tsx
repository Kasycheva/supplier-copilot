import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { config, findings, mockFetch, overview, spend } from './fixtures'

beforeEach(() => {
  localStorage.clear()
  window.location.hash = ''
})
afterEach(() => vi.unstubAllGlobals())

const normal = (s: string | null) => (s ?? '').replace(/\s/g, ' ')

describe('Огляд', () => {
  it('показує суму під питанням і найбільші розбіжності з API', async () => {
    mockFetch({
      '/api/config': config,
      '/api/analytics/overview': overview,
      '/api/analytics/spend': spend,
      '/api/analytics/findings': findings,
    })
    render(<App />)
    const tile = await screen.findByText('Під питанням, з ПДВ')
    expect(normal(tile.parentElement!.textContent)).toContain('30 060,20 грн')
    expect(await screen.findByRole('button', { name: 'ЧЗ-00014' })).toBeInTheDocument()
    expect(screen.getAllByText('Дубль накладної').length).toBeGreaterThan(0)
  })

  it('перемикає мову на англійську', async () => {
    mockFetch({ '/api/config': config, '/api/analytics/overview': overview, '/api/analytics/spend': spend, '/api/analytics/findings': findings })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'EN' }))
    expect(await screen.findByRole('heading', { name: 'Purchasing overview' })).toBeInTheDocument()
    expect(localStorage.getItem('lang')).toBe('en')
  })

  it('показує помилку й кнопку повтору, якщо сервер не відповів', async () => {
    mockFetch({ '/api/config': config, '/api/analytics/spend': spend, '/api/analytics/findings': findings,
      '/api/analytics/overview': () => new Response(JSON.stringify({ detail: 'База не настроена' }), { status: 503 }) })
    render(<App />)
    expect((await screen.findAllByRole('alert'))[0]).toHaveTextContent('База не настроена')
    expect(screen.getAllByRole('button', { name: 'Спробувати ще раз' }).length).toBeGreaterThan(0)
  })
})

describe('Агент', () => {
  it('відповідає на приклад із посиланням на пункт договору', async () => {
    window.location.hash = '#/agent'
    const fetchMock = mockFetch({
      '/api/config': config,
      '/api/agent/ask': {
        question: 'q', language: 'uk', route: 'contracts', answer: 'Протягом 10 банківських днів.',
        sources: [{ kind: 'clause', ref: 'ЗО-12/2025 ред.2 п.3.1' }], sql: null, rows: [],
        hits: [{ supplier_code: 'ZO', contract_number: 'ЗО-12/2025', version: 2, clause_no: '3.1', body: 'Покупець оплачує протягом 10 банківських днів.' }],
        grounded: true, unverified_numbers: [], seconds: 2.1,
      },
    })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'Який строк оплати зараз у договорі із Зерновим Обрієм?' }))
    expect(await screen.findByText('Протягом 10 банківських днів.')).toBeInTheDocument()
    expect(screen.getAllByText('ЗО-12/2025 ред.2 п.3.1').length).toBeGreaterThan(0)
    expect(screen.getByText('Усі числа відповіді є в даних')).toBeInTheDocument()
    const call = fetchMock.mock.calls.find(([url]) => String(url) === '/api/agent/ask')!
    expect(JSON.parse(String(call[1]!.body))).toEqual({ question: 'Який строк оплати зараз у договорі із Зерновим Обрієм?' })
  })

  it('повідомляє про ліміт запитань зрозумілим текстом', async () => {
    window.location.hash = '#/agent'
    mockFetch({ '/api/config': config, '/api/agent/ask': () => new Response(JSON.stringify({ detail: 'limit' }), { status: 429 }) })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'Which supplier is not a VAT payer?' }))
    expect(await screen.findByText('Ліміт запитань на годину вичерпано. Спробуйте пізніше.')).toBeInTheDocument()
  })
})

describe('Накладні — приклад', () => {
  it('проганяє приклад через граф і не дає підтвердити', async () => {
    window.location.hash = '#/invoices'
    mockFetch({
      '/api/config': config,
      '/api/catalog': { suppliers: [], locations: [], products: [{ code: 'CHOC', name: 'Шоколад чорний', unit: 'кг', group_name: '', category_code: 'RAW', category_name: 'Сировина' }], months: [] },
      '/api/invoices/samples': [{ key: 'arithmetic', kind: 'pdf', invoice_number: 'ЦП-00043', supplier: 'CP' }],
      '/api/invoices/demo-run': {
        status: 'review', demo: true,
        review: {
          extracted: { number: 'ЦП-00043', invoice_date: '2026-04-15', supplier_name: 'ТОВ «Цукрова Пристань»', delivery_to: '',
            lines: [{ line_no: 1, kind: 'goods', written_name: 'Шоколад черн. 54% краплі', unit: 'кг', qty: '5', price: '310.00', amount: '1650.00' }],
            subtotal: '1650.00', vat: '330.00', total: '1980.00' },
          extract_method: 'pdf', supplier_code: 'CP', location_code: 'CEN',
          matches: [{ line_no: 1, product_code: 'CHOC', method: 'exact', candidates: [] }],
          issues: [{ code: 'line_amount', message: 'Рядок 1: 5 × 310,00 = 1 550,00, а в накладній 1 650,00', line_no: 1, severity: 'error' }],
        },
      },
      '/api/invoices': { total: 0, items: [] },
    })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: /Помилка в сумі рядка/ }))
    expect(await screen.findByText('Рядок 1: 5 × 310,00 = 1 550,00, а в накладній 1 650,00')).toBeInTheDocument()
    const table = screen.getAllByRole('table')[0]
    expect(within(table).getByText(/точний збіг/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Підтвердити' })).toBeDisabled()
    expect(screen.getByText('Це приклад: рішення не зберігається.')).toBeInTheDocument()
  })
})
