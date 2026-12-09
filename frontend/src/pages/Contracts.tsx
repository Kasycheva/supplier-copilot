import { useState, type FormEvent } from 'react'
import { get, query, useApi, type ApiError, type Catalog, type ClauseHit, type Comparison } from '../api'
import { Assessment, PageHead } from '../components/Layout'
import { Async, Empty, ErrorBox, Loading } from '../components/States'
import { date, useI18n, type Key } from '../i18n'
import { href, navigate } from '../router'

export function Contracts({ params }: { params: URLSearchParams }) {
  const { t } = useI18n()
  const catalog = useApi<Catalog>('/api/catalog')
  const supplier = params.get('supplier') ?? 'VF'
  const comparison = useApi<Comparison>(`/api/contracts/${supplier}/compare`)

  return (
    <>
      <PageHead title={t('contracts.title')} subtitle={t('contracts.subtitle')} />

      <section className="card">
        <div className="card-head">
          <h2>{t('contracts.compare')}</h2>
          <Async state={catalog} rows={1}>
            {(c) => (
              <label className="field">
                {t('common.supplier')}
                <select value={supplier} onChange={(e) => navigate(href('contracts', null, { supplier: e.target.value }))}>
                  {c.suppliers.map((s) => (
                    <option key={s.code} value={s.code}>{s.name}</option>
                  ))}
                </select>
              </label>
            )}
          </Async>
        </div>
        <Async state={comparison} rows={4}>
          {(cmp) => <ComparisonView cmp={cmp} />}
        </Async>
      </section>

      <SearchCard />
    </>
  )
}

function ComparisonView({ cmp }: { cmp: Comparison }) {
  const { t, lang } = useI18n()
  // Спершу невигідне — це те, що власникові важливо побачити першим
  const order = { bad: 0, good: 1, neutral: 2 }
  const changes = [...cmp.changes].sort((a, b) => order[a.assessment] - order[b.assessment])
  return (
    <>
      <p className="muted" style={{ margin: 0, fontSize: 14 }}>
        {cmp.old.number} · {t('contracts.versions', { old: cmp.old.version, new: cmp.new.version })} ({date(cmp.new.effective_from, lang)}) ·{' '}
        {t('contracts.counts', cmp.counts)}
      </p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {changes.map((c, i) => (
          <article key={i} style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 14, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              <Assessment value={c.assessment} />
              <span className="small muted">
                {t(`change.${c.change}` as Key)} ·{' '}
                {c.change === 'renumbered'
                  ? `${c.clause_old} → ${c.clause_new}`
                  : [c.clause_old, c.clause_new].filter(Boolean).map((n) => (n === 'Додаток 1' ? n : t('contracts.clause', { n: n! }))).filter((v, k, a) => a.indexOf(v) === k).join(' → ')}
              </span>
              <strong style={{ fontSize: 14 }}>{c.topic}</strong>
            </div>
            {c.summary && <p style={{ margin: 0, fontSize: 15 }}>{c.summary}</p>}
            {!c.verified && <p className="notice" style={{ margin: 0 }}>{t('contracts.unverified')}</p>}
            {(c.quote_old || c.quote_new) && (
              <div className="row" style={{ gap: 10 }}>
                {c.quote_old && (
                  <div style={{ flex: '1 1 260px' }}>
                    <div className="small muted">{t('contracts.was')}</div>
                    <div className="quote old">{c.quote_old}</div>
                  </div>
                )}
                {c.quote_new && (
                  <div style={{ flex: '1 1 260px' }}>
                    <div className="small muted">{t('contracts.became')}</div>
                    <div className="quote new">{c.quote_new}</div>
                  </div>
                )}
              </div>
            )}
          </article>
        ))}
      </div>
    </>
  )
}

function SearchCard() {
  const { t, lang } = useI18n()
  const [q, setQ] = useState('')
  const [on, setOn] = useState('')
  const [state, setState] = useState<{ loading: boolean; error: ApiError | null; hits: ClauseHit[] | null }>({ loading: false, error: null, hits: null })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (q.trim().length < 3) return
    setState({ loading: true, error: null, hits: null })
    get<ClauseHit[]>(`/api/contracts/search${query({ q, on })}`)
      .then((hits) => setState({ loading: false, error: null, hits }))
      .catch((error: ApiError) => setState({ loading: false, error, hits: null }))
  }

  return (
    <section className="card">
      <h2>{t('contracts.search')}</h2>
      <form className="filters" onSubmit={submit}>
        <label className="field" style={{ flex: '1 1 320px' }}>
          <span className="visually-hidden">{t('contracts.search')}</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('contracts.searchPlaceholder')} />
        </label>
        <label className="field">
          {t('contracts.onDate')}
          <input type="date" value={on} onChange={(e) => setOn(e.target.value)} />
        </label>
        <button type="submit" className="btn" disabled={state.loading}>{t('contracts.searchButton')}</button>
      </form>
      {state.loading && <Loading />}
      {state.error && <ErrorBox error={state.error} />}
      {state.hits && state.hits.length === 0 && <Empty />}
      {state.hits?.map((h) => (
        <article key={`${h.contract_number}-${h.version}-${h.clause_no}`} style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 4 }}>
          <div className="small muted">
            {h.supplier_name} · {h.contract_number} {lang === 'uk' ? 'ред.' : 'v.'}{h.version} {t('contracts.clause', { n: h.clause_no })} · {h.section} ·{' '}
            {t('contracts.similarity', { s: h.similarity.toFixed(2) })}
          </div>
          <p style={{ margin: 0 }}>{h.body}</p>
        </article>
      ))}
    </section>
  )
}
