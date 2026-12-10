// Запити до бекенду (FastAPI) і типи відповідей. Ключі моделі та бази сюди ніколи не потрапляють —
// фронтенд спілкується лише з нашим API.
import { useCallback, useEffect, useState } from 'react'
import { getDataset } from './dataset'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const dataset = getDataset()
  const headers = new Headers(init?.headers)
  if (dataset) headers.set('X-Dataset', dataset)
  const response = await fetch(path, { ...init, headers })
  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      /* тіло не JSON */
    }
    throw new ApiError(response.status, detail)
  }
  return (await response.json()) as T
}

export const get = <T,>(path: string) => request<T>(path)
export const post = <T,>(path: string, body: unknown) =>
  request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const upload = <T,>(path: string, file: File) => {
  const form = new FormData()
  form.append('file', file)
  return request<T>(path, { method: 'POST', body: form })
}

export function query(params: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '' && v !== false) q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

/** Завантаження даних: { data, error, loading, reload }. Повторний запит при зміні path.
 *  «Завантажується» обчислюється, а не зберігається: відповідь пам'ятає, для якої адреси вона прийшла. */
export function useApi<T>(path: string | null) {
  const [result, setResult] = useState<{ key: string; data: T | null; error: ApiError | null } | null>(null)
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((n) => n + 1), [])
  const key = path === null ? null : `${path}#${tick}`

  useEffect(() => {
    if (path === null || key === null) return
    let alive = true
    get<T>(path)
      .then((data) => alive && setResult({ key, data, error: null }))
      .catch((e: unknown) =>
        alive && setResult({ key, data: null, error: e instanceof ApiError ? e : new ApiError(0, String(e)) }),
      )
    return () => {
      alive = false
    }
  }, [path, key])

  const current = result !== null && result.key === key ? result : null
  return { data: current?.data ?? null, error: current?.error ?? null, loading: key !== null && current === null, reload }
}

// ---------- типи відповідей ----------

export type AppConfig = {
  environment: string
  allow_uploads: boolean
  contact_url: string | null
  dataset: string
  company: string
  language: 'uk' | 'en'
  currency: string
  currency_symbol: string
  vat_rate: string
  vat_by_line: boolean
  datasets: { code: string; company: string; language: 'uk' | 'en'; currency: string }[]
}

export type Catalog = {
  suppliers: { code: string; name: string; vat_payer: boolean }[]
  locations: { code: string; name: string }[]
  products: { code: string; name: string; unit: string; group_name: string; category_code: string; category_name: string }[]
  months: string[]
}

export type FindingKind = string

export type Overview = {
  invoices: number
  purchases_total: string
  period: { from: string; to: string }
  under_question: string
  findings_by_kind: { kind: FindingKind; cases: number; overpayment: string }[]
  findings_by_supplier: { supplier_code: string; supplier_name: string; cases: number; overpayment: string }[]
  price_changes: PriceChange[]
  contract_changes: { supplier_code: string; supplier_name: string; good: number; bad: number; neutral: number }[]
}

export type PriceChange = {
  product_code: string
  product_name: string
  group_name: string
  first_month: string
  last_month: string
  first_price: string
  last_price: string
  change_pct: string
}

export type Finding = {
  id: number
  kind: FindingKind
  invoice_number: string
  invoice_date: string
  supplier_code: string
  supplier_name: string
  location_name: string
  line_no: number | null
  act_number: string | null
  contract_number: string | null
  contract_version: number | null
  clause_no: string | null
  expected: string
  actual: string
  overpayment: string
  invoice_document_id: number | null
  act_document_id: number | null
  contract_document_id: number | null
}

export type SpendRow = { month: string; name: string; amount: string }

export type PriceHistory = {
  product_code: string
  product_name: string
  unit: string
  months: { month: string; supplier_code: string; avg_price: string; deliveries: number }[]
  contract_prices: { supplier_code: string; version: number; effective_from: string; price: string; prices_include_vat: boolean }[]
}

export type SupplierCompare = {
  product_code: string
  product_name: string
  supplier_code: string
  supplier_name: string
  vat_payer: boolean
  avg_price: string
  avg_price_with_vat: string
  deliveries: number
}

export type NewItem = { item: string; product_name: string | null; written_name: string; supplier_code: string; first_date: string }

export type InvoiceListItem = {
  id: number
  number: string
  invoice_date: string
  supplier_code: string
  supplier_name: string
  location_name: string
  total: string
  document_id: number | null
  findings: number
  overpayment: string
}

export type InvoiceDetail = {
  id: number
  number: string
  invoice_date: string
  supplier_name: string
  location_name: string
  subtotal: string
  vat: string
  total: string
  document_id: number | null
  contract_number: string | null
  contract_version: number | null
  contract_document_id: number | null
  lines: {
    line_no: number
    kind: string
    written_name: string
    product_code: string | null
    product_name: string | null
    category_name: string | null
    unit: string
    qty: string
    price: string
    amount: string
    vat_rate: string | null
    match_method: string | null
  }[]
  findings: {
    kind: FindingKind
    line_no: number | null
    clause_no: string | null
    expected: string
    actual: string
    overpayment: string
    act_number: string | null
    act_document_id: number | null
  }[]
}

export type Review = {
  extracted: {
    number: string
    invoice_date: string
    supplier_name: string
    delivery_to: string
    lines: { line_no: number; kind: string; written_name: string; unit: string; qty: string; price: string; amount: string }[]
    subtotal: string
    vat: string
    total: string
  }
  extract_method: 'pdf' | 'llm'
  supplier_code: string | null
  location_code: string | null
  matches: { line_no: number; product_code: string | null; method: string | null; candidates: string[] }[]
  issues: { code: string; message: string; line_no: number | null; severity: string }[]
}

export type ReviewResponse = { status: string; thread_id?: string; demo?: boolean; review?: Review; invoice_id?: number | null }

export type Sample = { key: string; kind: 'pdf' | 'photo'; invoice_number: string; supplier: string | null }

export type Change = {
  change: 'added' | 'removed' | 'changed' | 'renumbered'
  assessment: 'good' | 'bad' | 'neutral'
  topic: string
  clause_old: string | null
  clause_new: string | null
  quote_old: string | null
  quote_new: string | null
  summary: string | null
  source: 'code' | 'llm'
  verified: boolean
}

export type Comparison = {
  supplier_code: string
  supplier_name: string
  old: { number: string; version: number; effective_from: string }
  new: { number: string; version: number; effective_from: string }
  changes: Change[]
  counts: { good: number; bad: number; neutral: number }
}

export type ClauseHit = {
  supplier_code: string
  supplier_name: string
  contract_number: string
  version: number
  effective_from: string
  effective_to: string | null
  clause_no: string
  section: string
  body: string
  similarity: number
}

export type AgentReply = {
  question: string
  language: string
  route: 'contracts' | 'data' | 'both' | 'out_of_scope'
  answer: string
  sources: { kind: string; ref: string }[]
  sql: string | null
  rows: Record<string, unknown>[]
  hits: { supplier_code: string; contract_number: string; version: number; clause_no: string; body: string; ref: string }[]
  grounded: boolean
  unverified_numbers: string[]
  seconds: number
}
