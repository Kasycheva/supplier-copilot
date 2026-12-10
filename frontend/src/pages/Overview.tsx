import { useState } from 'react'
import { query, useApi, type Catalog, type Finding, type Overview as OverviewData, type SpendRow } from '../api'
import { BarChart, HBars } from '../components/Charts'
import { DocLink } from '../components/DocumentPanel'
import { PageHead } from '../components/Layout'
import { kindLabel, shortName } from '../labels'
import { Async } from '../components/States'
import { useCurrency } from '../currency'
import { amount, compactMoney, date, money, monthLabel, useI18n } from '../i18n'
import { href } from '../router'

export function Overview() {
  const { t, lang } = useI18n()
  const currency = useCurrency()
  const [location, setLocation] = useState('') // '' — усі об'єкти разом
  const catalog = useApi<Catalog>('/api/catalog')
  const overview = useApi<OverviewData>(`/api/analytics/overview${query({ location })}`)
  const spend = useApi<SpendRow[]>(`/api/analytics/spend${query({ by: 'location', location })}`)
  const findings = useApi<Finding[]>(`/api/analytics/findings${query({ location })}`)

  return (
    <>
      <Async state={overview} rows={2}>
        {(o) => (
          <PageHead
            title={t('overview.title')}
            subtitle={t('overview.period', {
              from: monthLabel(o.period.from, lang, 'long'),
              to: monthLabel(o.period.to, lang, 'long'),
              invoices: o.invoices,
            })}
            action={
              <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <label className="field">
                  {t('common.location')}
                  <select value={location} onChange={(e) => setLocation(e.target.value)}>
                    <option value="">{t('overview.allLocations')}</option>
                    {catalog.data?.locations.map((l) => (
                      <option key={l.code} value={l.code}>{l.name}</option>
                    ))}
                  </select>
                </label>
                <a className="btn" href={href('agent')} style={{ color: '#fff' }}>
                  {t('overview.askAgent')}
                </a>
              </div>
            }
          />
        )}
      </Async>

      <Async state={overview} rows={2}>
        {(o) => {
          const under = Number(o.under_question)
          const total = Number(o.purchases_total)
          const cases = o.findings_by_kind.reduce((s, k) => s + k.cases, 0)
          const good = o.contract_changes.reduce((s, c) => s + c.good, 0)
          const bad = o.contract_changes.reduce((s, c) => s + c.bad, 0)
          const neutral = o.contract_changes.reduce((s, c) => s + c.neutral, 0)
          return (
            <div className="tiles">
              <div className="tile">
                <span className="tile-label">{t('overview.underQuestion')}</span>
                <span className="tile-value num bad">{money(under, lang, currency)}</span>
                <span className="tile-note">{t('overview.shareOfPurchases', { pct: amount((under / total) * 100, lang) })}</span>
              </div>
              <div className="tile">
                <span className="tile-label">{t('overview.findings')}</span>
                <span className="tile-value num">{cases}</span>
                <span className="tile-note">{t('overview.findingsNote', { n: cases, total: o.invoices })}</span>
              </div>
              <div className="tile">
                <span className="tile-label">{t('overview.purchases')}</span>
                <span className="tile-value num">{compactMoney(total, lang, currency)}</span>
                <span className="tile-note">{t('overview.purchasesNote')}</span>
              </div>
              <div className="tile">
                <span className="tile-label">{t('overview.contractChanges')}</span>
                <span className="tile-value num">{good + bad + neutral}</span>
                <span className="tile-note">{t('overview.contractChangesNote', { bad, good })}</span>
              </div>
            </div>
          )
        }}
      </Async>

      <div className="row">
        <section className="card wide">
          <h2>{t('overview.spendByMonth')}</h2>
          <Async state={spend}>
            {(rows) => {
              const byMonth = new Map<string, number>()
              for (const r of rows) byMonth.set(r.month, (byMonth.get(r.month) ?? 0) + Number(r.amount))
              const items = [...byMonth].map(([m, v]) => ({ key: m, label: monthLabel(m, lang), value: v }))
              const peak = items.reduce((a, b) => (b.value > a.value ? b : a), items[0])
              return (
                <BarChart
                  items={items}
                  highlight={peak?.key}
                  label={t('overview.spendByMonth')}
                  format={(v) => `${amount(v / 1000, lang, 0)}${lang === 'uk' ? ' тис.' : 'k'}`}
                />
              )
            }}
          </Async>
        </section>
        <section className="card">
          <h2>{t('overview.whyOverpay')}</h2>
          <Async state={overview}>
            {(o) => {
              const top = o.findings_by_kind.slice(0, 5)
              const rest = o.findings_by_kind.slice(5)
              const items = top.map((k) => ({ key: k.kind, label: `${kindLabel(t, k.kind)} · ${k.cases}`, value: Number(k.overpayment) }))
              if (rest.length)
                items.push({
                  key: 'other',
                  label: `${lang === 'uk' ? 'Інші' : 'Other'} ${rest.length} · ${rest.reduce((s, k) => s + k.cases, 0)}`,
                  value: rest.reduce((s, k) => s + Number(k.overpayment), 0),
                  muted: true,
                } as (typeof items)[number])
              return <HBars items={items} format={(v) => amount(v, lang)} />
            }}
          </Async>
        </section>
      </div>

      <div className="row">
        <section className="card wide">
          <div className="card-head">
            <h2>{t('overview.topFindings')}</h2>
            <a href={href('invoices', null, { issues: '1' })} style={{ fontSize: 14, fontWeight: 500, padding: '10px 0' }}>
              {t('overview.allFindings')}
            </a>
          </div>
          <Async state={findings}>
            {(rows) => (
              <div className="table-wrap">
                <table className="t">
                  <thead>
                    <tr>
                      <th scope="col" style={{ width: '17%' }}>{t('findings.invoice')}</th>
                      <th scope="col" style={{ width: '22%' }}>{t('common.supplier')}</th>
                      <th scope="col" style={{ width: '19%' }}>{t('common.location')}</th>
                      <th scope="col" style={{ width: '28%' }}>{t('findings.what')}</th>
                      <th scope="col" className="r" style={{ width: '14%' }}>{t('findings.overpayment')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.slice(0, 6).map((f) => (
                      <tr key={f.id}>
                        <th scope="row">
                          <DocLink id={f.invoice_document_id} title={`${t('findings.invoice')} ${f.invoice_number}`}>
                            {f.invoice_number}
                          </DocLink>
                          <div className="small muted">{date(f.invoice_date, lang)}</div>
                        </th>
                        <td>{shortName(f.supplier_name)}</td>
                        <td>{f.location_name}</td>
                        <td>{kindLabel(t, f.kind)}</td>
                        <td className="r num bad" style={{ fontWeight: 600 }}>{amount(f.overpayment, lang)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Async>
        </section>
        <section className="card">
          <h2>{t('overview.priceChanges')}</h2>
          <Async state={overview}>
            {(o) => (
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                {o.price_changes.map((p) => (
                  <a
                    key={p.product_code}
                    href={href('analytics', null, { product: p.product_code })}
                    style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '10px 0', borderBottom: '1px solid var(--border)', color: 'var(--text)', textDecoration: 'none', fontSize: 14 }}
                  >
                    <span>{p.product_name}</span>
                    <span className="num bad" style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
                      +{amount(p.change_pct, lang, 1)}%
                    </span>
                  </a>
                ))}
              </div>
            )}
          </Async>
        </section>
      </div>
    </>
  )
}
