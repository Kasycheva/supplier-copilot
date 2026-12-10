import { useState } from 'react'
import {
  ApiError, post, query, upload, useApi,
  type AppConfig, type Catalog, type InvoiceDetail, type InvoiceListItem, type Review, type ReviewResponse, type Sample,
} from '../api'
import { DocLink } from '../components/DocumentPanel'
import { PageHead } from '../components/Layout'
import { kindLabel, shortName } from '../labels'
import { Async, Empty, ErrorBox, Loading } from '../components/States'
import { amount, date, monthLabel, useI18n, type Key } from '../i18n'
import { href } from '../router'

const PAGE = 25

export function Invoices({ id, config, params }: { id: string | null; config: AppConfig | null; params: URLSearchParams }) {
  const { t } = useI18n()
  if (id) return <InvoiceCard id={id} byLine={config?.vat_by_line ?? false} />
  return (
    <>
      <PageHead title={t('invoices.title')} subtitle={t('invoices.subtitle')} />
      <Recognition config={config} />
      <InvoiceList initialIssues={params.get('issues') === '1'} />
    </>
  )
}

// ---------- список ----------

function InvoiceList({ initialIssues }: { initialIssues: boolean }) {
  const { t, lang } = useI18n()
  const catalog = useApi<Catalog>('/api/catalog')
  const [filters, setFilters] = useState({ supplier: '', location: '', month: '', only_issues: initialIssues })
  const [offset, setOffset] = useState(0)
  const list = useApi<{ total: number; items: InvoiceListItem[] }>(`/api/invoices${query({ ...filters, limit: PAGE, offset })}`)
  const set = (patch: Partial<typeof filters>) => {
    setFilters((f) => ({ ...f, ...patch }))
    setOffset(0)
  }

  return (
    <section className="card">
      <Async state={catalog} rows={1}>
        {(c) => (
          <div className="filters">
            <label className="field">
              {t('common.supplier')}
              <select value={filters.supplier} onChange={(e) => set({ supplier: e.target.value })}>
                <option value="">{t('common.all')}</option>
                {c.suppliers.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
              </select>
            </label>
            <label className="field">
              {t('common.location')}
              <select value={filters.location} onChange={(e) => set({ location: e.target.value })}>
                <option value="">{t('common.all')}</option>
                {c.locations.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
              </select>
            </label>
            <label className="field">
              {t('common.month')}
              <select value={filters.month} onChange={(e) => set({ month: e.target.value })}>
                <option value="">{t('common.all')}</option>
                {c.months.map((m) => <option key={m} value={m}>{monthLabel(m, lang, 'long')}</option>)}
              </select>
            </label>
            <label className="check">
              <input type="checkbox" checked={filters.only_issues} onChange={(e) => set({ only_issues: e.target.checked })} />
              {t('invoices.onlyIssues')}
            </label>
          </div>
        )}
      </Async>
      <Async state={list} rows={6}>
        {(data) =>
          data.items.length === 0 ? (
            <Empty />
          ) : (
            <>
              <p className="small muted" style={{ margin: 0 }}>{t('invoices.found', { n: data.total })}</p>
              <div className="table-wrap">
                <table className="t">
                  <thead>
                    <tr>
                      <th scope="col" style={{ width: '16%' }}>{t('findings.invoice')}</th>
                      <th scope="col" style={{ width: '14%' }}>{lang === 'uk' ? 'Дата' : 'Date'}</th>
                      <th scope="col" style={{ width: '24%' }}>{t('common.supplier')}</th>
                      <th scope="col" style={{ width: '20%' }}>{t('common.location')}</th>
                      <th scope="col" className="r" style={{ width: '13%' }}>{t('invoices.total')}</th>
                      <th scope="col" className="r" style={{ width: '13%' }}>{t('findings.overpayment')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((i) => (
                      <tr key={i.id}>
                        <th scope="row"><a href={href('invoices', i.id)}>{i.number}</a></th>
                        <td className="num">{date(i.invoice_date, lang)}</td>
                        <td>{shortName(i.supplier_name)}</td>
                        <td>{i.location_name}</td>
                        <td className="r num">{amount(i.total, lang)}</td>
                        <td className={`r num ${i.findings ? 'bad' : 'muted'}`} style={{ fontWeight: i.findings ? 600 : 400 }}>
                          {i.findings ? amount(i.overpayment, lang) : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                <button type="button" className="btn secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                  {t('invoices.prev')}
                </button>
                <button type="button" className="btn secondary" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
                  {t('invoices.next')}
                </button>
              </div>
            </>
          )
        }
      </Async>
    </section>
  )
}

// ---------- картка ----------

function InvoiceCard({ id, byLine }: { id: string; byLine: boolean }) {
  // Колонки: № | як написано | товар | к-сть | ціна | [ставка ПДВ] | сума
  const widths = byLine ? [5, 27, 19, 11, 12, 10, 16] : [5, 33, 22, 12, 14, 14]
  const { t, lang } = useI18n()
  const inv = useApi<InvoiceDetail>(`/api/invoices/${id}`)
  return (
    <Async state={inv} rows={8}>
      {(d) => (
        <>
          <PageHead
            title={`${t('findings.invoice')} ${d.number}`}
            subtitle={`${date(d.invoice_date, lang)} · ${d.supplier_name} · ${d.location_name}`}
            action={<a className="btn secondary" href={href('invoices')}>{t('invoices.back')}</a>}
          />
          <div className="row">
            <section className="card wide">
              <div className="card-head">
                <h2>{t('invoices.lines')}</h2>
                <span style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 14 }}>
                  <DocLink id={d.document_id} title={`${t('findings.invoice')} ${d.number}`}>{t('common.document')}</DocLink>
                  {d.contract_number && (
                    <DocLink id={d.contract_document_id} title={t('invoices.contract', { n: d.contract_number, v: d.contract_version ?? '' })}>
                      {t('invoices.contract', { n: d.contract_number, v: d.contract_version ?? '' })}
                    </DocLink>
                  )}
                </span>
              </div>
              <div className="table-wrap">
                <table className="t">
                  <thead>
                    <tr>
                      <th scope="col" style={{ width: `${widths[0]}%` }}>№</th>
                      <th scope="col" style={{ width: `${widths[1]}%` }}>{lang === 'uk' ? 'Як у накладній' : 'As written'}</th>
                      <th scope="col" style={{ width: `${widths[2]}%` }}>{t('invoices.product')}</th>
                      <th scope="col" className="r" style={{ width: `${widths[3]}%` }}>{t('invoices.qty')}</th>
                      <th scope="col" className="r" style={{ width: `${widths[4]}%` }}>{t('invoices.price')}</th>
                      {byLine && <th scope="col" className="r" style={{ width: `${widths[5]}%` }}>{t('invoices.vatRate')}</th>}
                      <th scope="col" className="r" style={{ width: `${widths[widths.length - 1]}%` }}>{t('common.amount')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.lines.map((l) => {
                      const flagged = d.findings.some((f) => f.line_no === l.line_no)
                      return (
                        <tr key={l.line_no} style={flagged ? { background: '#fff7ed' } : undefined}>
                          <td className="num">{l.line_no}</td>
                          <th scope="row" style={{ fontWeight: 500 }}>{l.written_name}</th>
                          <td className="small">
                            {l.product_name ?? <span className="muted">{l.kind === 'goods' ? t('invoices.match.none') : '—'}</span>}
                            {l.category_name && <div className="muted">{l.category_name}</div>}
                          </td>
                          <td className="r num">{l.kind === 'goods' ? `${amount(l.qty, lang, Number(l.qty) % 1 ? 1 : 0)} ${l.unit}` : ''}</td>
                          <td className="r num">{l.kind === 'goods' ? amount(l.price, lang) : ''}</td>
                          {byLine && (
                            <td className="r num">
                              {l.vat_rate === null ? '' : `${amount(l.vat_rate, lang, Number(l.vat_rate) % 1 ? 1 : 0)}%`}
                            </td>
                          )}
                          <td className="r num">{amount(l.amount, lang)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                  <tfoot>
                    <tr><td><br /></td><th scope="row">{t('invoices.subtotal')}</th><td><br /></td><td><br /></td><td><br /></td>{byLine && <td><br /></td>}<td className="r num">{amount(d.subtotal, lang)}</td></tr>
                    <tr><td><br /></td><th scope="row">{t('invoices.vat')}</th><td><br /></td><td><br /></td><td><br /></td>{byLine && <td><br /></td>}<td className="r num">{amount(d.vat, lang)}</td></tr>
                    <tr><td><br /></td><th scope="row">{t('invoices.total')}</th><td><br /></td><td><br /></td><td><br /></td>{byLine && <td><br /></td>}<td className="r num" style={{ fontWeight: 700 }}>{amount(d.total, lang)}</td></tr>
                  </tfoot>
                </table>
              </div>
            </section>
            <section className="card">
              <h2>{t('invoices.findingsTitle')}</h2>
              {d.findings.length === 0 && <p className="muted" style={{ margin: 0 }}>{t('invoices.noFindings')}</p>}
              {d.findings.map((f, i) => (
                <article key={i} style={{ display: 'flex', flexDirection: 'column', gap: 6, borderTop: i ? '1px solid var(--border)' : 0, paddingTop: i ? 12 : 0 }}>
                  <strong>{kindLabel(t, f.kind)}{f.line_no ? ` · ${lang === 'uk' ? 'рядок' : 'line'} ${f.line_no}` : ''}</strong>
                  <div className="small"><span className="muted">{t('findings.expected')}:</span> {f.expected}</div>
                  <div className="small"><span className="muted">{t('findings.actual')}:</span> {f.actual}</div>
                  <div className="num bad" style={{ fontWeight: 700 }}>{t('findings.overpayment')}: {amount(f.overpayment, lang)}</div>
                  <div className="small" style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                    {f.clause_no && <span className="muted">{d.contract_number} · {/^\d+(\.\d+)*$/.test(f.clause_no) ? t('contracts.clause', { n: f.clause_no }) : f.clause_no}</span>}
                    {f.act_number && <DocLink id={f.act_document_id} title={t('invoices.act', { n: f.act_number })}>{t('invoices.act', { n: f.act_number })}</DocLink>}
                  </div>
                </article>
              ))}
            </section>
          </div>
        </>
      )}
    </Async>
  )
}

// ---------- розпізнавання: приклад або завантаження ----------

function Recognition({ config }: { config: AppConfig | null }) {
  const { t } = useI18n()
  const samples = useApi<Sample[]>(config && !config.allow_uploads ? '/api/invoices/samples' : null)
  const [run, setRun] = useState<{ loading: boolean; error: ApiError | null; result: ReviewResponse | null }>({ loading: false, error: null, result: null })
  const [decided, setDecided] = useState<string | null>(null)
  if (!config) return null

  const start = (promise: Promise<ReviewResponse>) => {
    setDecided(null)
    setRun({ loading: true, error: null, result: null })
    promise
      .then((result) => setRun({ loading: false, error: null, result }))
      .catch((error: ApiError) => setRun({ loading: false, error, result: null }))
  }
  const decide = (action: 'confirm' | 'reject') => {
    const thread = run.result?.thread_id
    if (!thread) return
    post<ReviewResponse>(`/api/invoices/review/${thread}`, { action })
      .then((r) => setDecided(r.status === 'confirmed' ? t('invoices.saved') : t('invoices.rejected')))
      .catch((error: ApiError) => setRun((s) => ({ ...s, error })))
  }

  return (
    <section className="card">
      <h2>{config.allow_uploads ? t('invoices.load') : t('invoices.demoTitle')}</h2>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>{config.allow_uploads ? t('invoices.uploadText') : t('invoices.demoText')}</p>
      {config.allow_uploads ? (
        <label className="field">
          <span className="visually-hidden">{t('invoices.load')}</span>
          <input type="file" accept="application/pdf,image/jpeg,image/png" onChange={(e) => e.target.files?.[0] && start(upload('/api/invoices', e.target.files[0]))} />
        </label>
      ) : (
        <Async state={samples} rows={1}>
          {(list) => (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              {list.map((s) => (
                <button key={s.key} type="button" className="chip" disabled={run.loading} onClick={() => start(post('/api/invoices/demo-run', { sample: s.key }))}>
                  {t(`invoices.sample.${s.key}` as Key)} · {s.invoice_number}
                </button>
              ))}
            </div>
          )}
        </Async>
      )}
      {run.loading && (
        <div role="status" className="notice info">{t('invoices.running')}</div>
      )}
      {run.error && <ErrorBox error={run.error} />}
      {run.result?.review && (
        <ReviewView review={run.result.review} demo={Boolean(run.result.demo)} decided={decided} onDecide={decide} />
      )}
    </section>
  )
}

function ReviewView({ review, demo, decided, onDecide }: { review: Review; demo: boolean; decided: string | null; onDecide: (a: 'confirm' | 'reject') => void }) {
  const { t, lang } = useI18n()
  const catalog = useApi<Catalog>('/api/catalog')
  const productName = (code: string | null) => catalog.data?.products.find((p) => p.code === code)?.name ?? code
  const x = review.extracted
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12, borderTop: '1px solid var(--border)', paddingTop: 14 }}>
      <div className="card-head">
        <strong>{t('invoices.review')}: {x.number} · {date(x.invoice_date, lang)} · {x.supplier_name}</strong>
        <span className="badge neutral">{t(`invoices.method.${review.extract_method}` as Key)}</span>
      </div>
      <div className="table-wrap">
        <table className="t">
          <thead>
            <tr>
              <th scope="col" style={{ width: '5%' }}>№</th>
              <th scope="col" style={{ width: '35%' }}>{lang === 'uk' ? 'Як у накладній' : 'As written'}</th>
              <th scope="col" style={{ width: '35%' }}>{t('invoices.product')}</th>
              <th scope="col" className="r" style={{ width: '25%' }}>{t('common.amount')}</th>
            </tr>
          </thead>
          <tbody>
            {x.lines.map((l) => {
              const m = review.matches.find((mm) => mm.line_no === l.line_no)
              return (
                <tr key={l.line_no}>
                  <td className="num">{l.line_no}</td>
                  <th scope="row" style={{ fontWeight: 500 }}>{l.written_name}</th>
                  <td className="small">
                    {l.kind !== 'goods' ? '—' : m?.product_code ? (
                      <>{productName(m.product_code)} <span className="muted">· {t(`invoices.match.${m.method}` as Key)}</span></>
                    ) : (
                      <span className="bad">{t('invoices.match.none')}</span>
                    )}
                  </td>
                  <td className="r num">{amount(l.amount, lang)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div>
        <strong>{t('invoices.issues')}</strong>
        {review.issues.length === 0 ? (
          <p className="muted" style={{ margin: '4px 0 0' }}>{t('invoices.noIssues')}</p>
        ) : (
          <ul style={{ margin: '6px 0 0', paddingLeft: 20 }}>
            {review.issues.map((i, k) => <li key={k} className={i.severity === 'error' ? 'bad' : undefined}>{i.message}</li>)}
          </ul>
        )}
      </div>
      {decided ? (
        <p className="notice info" role="status">{decided}</p>
      ) : (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <button type="button" className="btn" disabled={demo} onClick={() => onDecide('confirm')}>{t('invoices.confirm')}</button>
          <button type="button" className="btn secondary" disabled={demo} onClick={() => onDecide('reject')}>{t('invoices.reject')}</button>
          {demo && <span className="small muted">{t('invoices.demoNoSave')}</span>}
        </div>
      )}
      {!catalog.data && !catalog.error && <Loading rows={1} />}
    </div>
  )
}
