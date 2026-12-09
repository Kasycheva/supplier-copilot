import { useState } from 'react'
import { useApi, type Catalog, type NewItem, type PriceChange, type PriceHistory, type SpendRow, type SupplierCompare } from '../api'
import { LineChart, StackedBars, type Series } from '../components/Charts'
import { PageHead } from '../components/Layout'
import { Async, Empty } from '../components/States'
import { amount, date, monthLabel, useI18n, type Key } from '../i18n'
import { shortName } from '../labels'
import { href, navigate } from '../router'

type By = 'location' | 'category' | 'supplier'

export function Analytics({ params }: { params: URLSearchParams }) {
  const { t } = useI18n()
  const product = params.get('product') ?? 'BUTTER'
  return (
    <>
      <PageHead title={t('analytics.title')} subtitle={t('analytics.subtitle')} />
      <PriceCard product={product} />
      <div className="row">
        <SpendCard />
        <CompareCard />
      </div>
      <div className="row">
        <ChangesCard />
        <NewItemsCard />
      </div>
    </>
  )
}

function PriceCard({ product }: { product: string }) {
  const { t, lang } = useI18n()
  const catalog = useApi<Catalog>('/api/catalog')
  const history = useApi<PriceHistory>(`/api/analytics/prices/${product}`)
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t('analytics.priceHistory')}</h2>
        <Async state={catalog} rows={1}>
          {(c) => (
            <label className="field">
              {t('analytics.product')}
              <select value={product} onChange={(e) => navigate(href('analytics', null, { product: e.target.value }))}>
                {c.products.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}
              </select>
            </label>
          )}
        </Async>
      </div>
      <Async state={history} rows={5}>
        {(h) => {
          const xs = [...new Set(h.months.map((m) => m.month))].sort()
          const suppliers = [...new Set(h.months.map((m) => m.supplier_code))]
          const names = new Map(catalog.data?.suppliers.map((s) => [s.code, s.name]))
          const series: Series[] = suppliers.slice(0, 3).map((code) => ({
            key: code,
            label: shortName(names.get(code) ?? code),
            points: h.months.filter((m) => m.supplier_code === code).map((m) => ({ x: m.month, y: Number(m.avg_price) })),
          }))
          return h.months.length === 0 ? (
            <Empty />
          ) : (
            <>
              <LineChart
                series={series}
                xs={xs}
                xLabel={(x) => monthLabel(x, lang)}
                format={(v) => amount(v, lang)}
                label={`${t('analytics.priceHistory')}: ${h.product_name}`}
              />
              <p className="small muted" style={{ margin: 0 }}>
                {t('analytics.contractPrice')}:{' '}
                {h.contract_prices
                  .map((c) => `${names.get(c.supplier_code) ?? c.supplier_code} ${lang === 'uk' ? 'ред.' : 'v.'}${c.version} (${date(c.effective_from, lang)}) — ${amount(c.price, lang)} ${c.prices_include_vat ? t('common.withVat') : t('common.withoutVat')}`)
                  .join(' · ')}
              </p>
            </>
          )
        }}
      </Async>
    </section>
  )
}

function SpendCard() {
  const { t, lang } = useI18n()
  const [by, setBy] = useState<By>('location')
  const spend = useApi<SpendRow[]>(`/api/analytics/spend?by=${by}`)
  return (
    <section className="card wide">
      <div className="card-head">
        <h2>{t('analytics.spend')}</h2>
        <label className="field">
          {t('analytics.by')}
          <select value={by} onChange={(e) => setBy(e.target.value as By)}>
            {(['location', 'category', 'supplier'] as By[]).map((b) => <option key={b} value={b}>{t(`analytics.by.${b}` as Key)}</option>)}
          </select>
        </label>
      </div>
      <Async state={spend} rows={5}>
        {(rows) => {
          // Не більше 3 кольорових частин: решту складаємо в «Інше» (палітру перевірено на 3 кольори)
          const totals = new Map<string, number>()
          for (const r of rows) totals.set(r.name, (totals.get(r.name) ?? 0) + Number(r.amount))
          const ranked = [...totals].sort((a, b) => b[1] - a[1]).map(([n]) => n)
          const other = lang === 'uk' ? 'Інше' : 'Other'
          const keep = ranked.length > 3 ? ranked.slice(0, 3) : ranked
          const parts = ranked.length > 3 ? [...keep, other] : keep
          const data = rows.map((r) => ({ month: r.month, name: keep.includes(r.name) ? r.name : other, value: Number(r.amount) }))
          const months = [...new Set(rows.map((r) => r.month))].sort()
          return (
            <StackedBars
              months={months}
              parts={parts}
              rows={data}
              monthLabel={(m) => monthLabel(m, lang)}
              format={(v) => amount(v, lang)}
              label={t('analytics.spend')}
            />
          )
        }}
      </Async>
    </section>
  )
}

function CompareCard() {
  const { t, lang } = useI18n()
  const data = useApi<SupplierCompare[]>('/api/analytics/suppliers/compare')
  return (
    <section className="card">
      <h2>{t('analytics.compare')}</h2>
      <p className="small muted" style={{ margin: 0 }}>{t('analytics.compareNote')}</p>
      <Async state={data} rows={4}>
        {(rows) => {
          const products = [...new Set(rows.map((r) => r.product_code))]
          return rows.length === 0 ? (
            <Empty />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              {products.map((code) => {
                const items = rows.filter((r) => r.product_code === code)
                const best = Math.min(...items.map((r) => Number(r.avg_price_with_vat)))
                return (
                  <div key={code} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <strong style={{ fontSize: 14 }}>{items[0].product_name}</strong>
                    {items.map((r) => (
                      <div key={r.supplier_code} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 14 }}>
                        <span>
                          {shortName(r.supplier_name)}{' '}
                          <span className="muted small">
                            {amount(r.avg_price, lang)} {t('common.withoutVat')}
                            {!r.vat_payer && ` · ${t('analytics.notVatPayer')}`}
                          </span>
                        </span>
                        <span className="num" style={{ fontWeight: Number(r.avg_price_with_vat) === best ? 700 : 400, color: Number(r.avg_price_with_vat) === best ? 'var(--good)' : undefined, whiteSpace: 'nowrap' }}>
                          {Number(r.avg_price_with_vat) === best && <span aria-hidden="true">▼ </span>}
                          {amount(r.avg_price_with_vat, lang)}
                        </span>
                      </div>
                    ))}
                  </div>
                )
              })}
            </div>
          )
        }}
      </Async>
    </section>
  )
}

function ChangesCard() {
  const { t, lang } = useI18n()
  const data = useApi<PriceChange[]>('/api/analytics/price-changes')
  return (
    <section className="card wide">
      <h2>{t('analytics.priceChanges')}</h2>
      <Async state={data} rows={5}>
        {(rows) => (
          <div className="table-wrap">
            <table className="t">
              <thead>
                <tr>
                  <th scope="col" style={{ width: '46%' }}>{t('analytics.product')}</th>
                  <th scope="col" className="r" style={{ width: '18%' }}>{monthLabel(rows[0]?.first_month ?? '2026-01', lang)}</th>
                  <th scope="col" className="r" style={{ width: '18%' }}>{monthLabel(rows[0]?.last_month ?? '2026-06', lang)}</th>
                  <th scope="col" className="r" style={{ width: '18%' }}>{t('analytics.change')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.filter((r) => Number(r.change_pct) !== 0).map((r) => (
                  <tr key={r.product_code}>
                    <th scope="row" style={{ fontWeight: 500 }}>
                      <a href={href('analytics', null, { product: r.product_code })}>{r.product_name}</a>
                    </th>
                    <td className="r num">{amount(r.first_price, lang)}</td>
                    <td className="r num">{amount(r.last_price, lang)}</td>
                    <td className={`r num ${Number(r.change_pct) > 0 ? 'bad' : ''}`} style={{ fontWeight: 600, color: Number(r.change_pct) < 0 ? 'var(--good)' : undefined }}>
                      {Number(r.change_pct) > 0 ? '+' : ''}{amount(r.change_pct, lang, 1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </section>
  )
}

function NewItemsCard() {
  const { t, lang } = useI18n()
  const data = useApi<NewItem[]>('/api/analytics/new-items')
  return (
    <section className="card">
      <h2>{t('analytics.newItems')}</h2>
      <Async state={data} rows={3}>
        {(rows) =>
          rows.length === 0 ? <Empty /> : (
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              {rows.map((r) => (
                <div key={r.item} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '10px 0', borderBottom: '1px solid var(--border)', fontSize: 14 }}>
                  <span>{r.product_name ?? r.written_name} <span className="muted small">· {r.supplier_code}</span></span>
                  <span className="num muted" style={{ whiteSpace: 'nowrap' }}>{t('analytics.firstSeen')} {date(r.first_date, lang)}</span>
                </div>
              ))}
            </div>
          )
        }
      </Async>
    </section>
  )
}
