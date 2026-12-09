import { useState, type FormEvent } from 'react'
import { ApiError, post, type AgentReply } from '../api'
import { PageHead } from '../components/Layout'
import { useI18n, type Key } from '../i18n'

// Приклади — з еталонних запитань (data/ua/questions.yaml): на них перевірено, що відповіді правильні
const EXAMPLES = [
  'Де ми переплачуємо найбільше і скільки всього під питанням?',
  'Який строк оплати зараз у договорі із Зерновим Обрієм?',
  'У кого вигідніше купувати паперові пакети для хліба, якщо рахувати, скільки ми реально платимо?',
  'Which supplier is not a VAT payer?',
  'Can Цукрова Пристань raise prices without our consent?',
  'Hvor mye brukte vi på emballasje i mars 2026, uten MVA?',
]

type Entry = { question: string; reply?: AgentReply; error?: string }

export function Agent({ params }: { params: URLSearchParams }) {
  const { t } = useI18n()
  const [question, setQuestion] = useState(params.get('q') ?? '')
  const [entries, setEntries] = useState<Entry[]>([])
  const [busy, setBusy] = useState(false)

  const ask = (q: string) => {
    const text = q.trim()
    if (text.length < 3 || busy) return
    setBusy(true)
    setQuestion('')
    setEntries((list) => [{ question: text }, ...list])
    post<AgentReply>('/api/agent/ask', { question: text })
      .then((reply) => setEntries((list) => list.map((e, i) => (i === 0 ? { ...e, reply } : e))))
      .catch((e: unknown) => {
        const message =
          e instanceof ApiError && e.status === 429 ? t('agent.limit')
          : e instanceof ApiError && e.status === 503 ? t('agent.busy')
          : `${t('common.error')} ${e instanceof Error ? e.message : ''}`
        setEntries((list) => list.map((en, i) => (i === 0 ? { ...en, error: message } : en)))
      })
      .finally(() => setBusy(false))
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    ask(question)
  }

  return (
    <>
      <PageHead title={t('agent.title')} subtitle={t('agent.subtitle')} />
      <section className="card">
        <form className="ask" onSubmit={submit}>
          <label htmlFor="question" className="visually-hidden">{t('agent.placeholder')}</label>
          <input id="question" value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)} placeholder={t('agent.placeholder')} />
          <button type="submit" className="btn" style={{ minHeight: 52 }} disabled={busy}>{t('agent.ask')}</button>
        </form>
        <div>
          <div className="small muted" style={{ marginBottom: 8 }}>{t('agent.examples')}</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {EXAMPLES.map((q) => (
              <button key={q} type="button" className="chip" disabled={busy} onClick={() => ask(q)}>{q}</button>
            ))}
          </div>
        </div>
      </section>

      <div aria-live="polite" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        {entries.map((e, i) => <AnswerCard key={entries.length - i} entry={e} />)}
      </div>
    </>
  )
}

function AnswerCard({ entry }: { entry: Entry }) {
  const { t } = useI18n()
  const { reply } = entry
  return (
    <section className="card">
      <strong>{entry.question}</strong>
      {!reply && !entry.error && <p role="status" className="muted" style={{ margin: 0 }}>{t('agent.thinking')}</p>}
      {entry.error && <p role="alert" className="notice" style={{ margin: 0 }}>{entry.error}</p>}
      {reply && (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
            <span className="badge neutral">{t(`agent.route.${reply.route}` as Key)}</span>
            <span className="small muted">{reply.language.toUpperCase()} · {t('agent.seconds', { s: reply.seconds })}</span>
            {reply.route !== 'out_of_scope' && (
              reply.grounded
                ? <span className="badge good"><span aria-hidden="true">✓</span>{t('agent.grounded')}</span>
                : <span className="badge bad"><span aria-hidden="true">!</span>{t('agent.notGrounded', { n: reply.unverified_numbers.join(', ') })}</span>
            )}
          </div>
          <p className="answer">{reply.answer}</p>
          {reply.sources.length > 0 && (
            <div>
              <div className="small muted" style={{ marginBottom: 6 }}>{t('agent.sources')}</div>
              <div className="sources">
                {reply.sources.map((s) => {
                  const clause = reply.hits.find((h) => `${h.contract_number} ред.${h.version} п.${h.clause_no}` === s.ref)
                  return clause ? (
                    <details key={s.ref} style={{ flex: '1 1 100%' }}>
                      <summary>{s.ref}</summary>
                      <div className="quote new">{clause.body}</div>
                    </details>
                  ) : (
                    <span key={s.ref} className="source" style={{ display: 'inline-flex', alignItems: 'center' }}>{s.ref}</span>
                  )
                })}
              </div>
            </div>
          )}
          {(reply.sql || reply.hits.length > 0) && (
            <details>
              <summary>{t('agent.how')}</summary>
              {reply.sql && <pre className="sql">{reply.sql}</pre>}
              {reply.rows.length > 0 && <RowsTable rows={reply.rows.slice(0, 10)} />}
              {!reply.sql && reply.hits.map((h) => (
                <div key={`${h.contract_number}-${h.version}-${h.clause_no}`} className="quote" style={{ marginTop: 8 }}>
                  <div className="small muted">{h.contract_number} ред.{h.version} п.{h.clause_no}</div>
                  {h.body}
                </div>
              ))}
            </details>
          )}
        </>
      )}
    </section>
  )
}

function RowsTable({ rows }: { rows: Record<string, unknown>[] }) {
  const cols = Object.keys(rows[0])
  return (
    <div className="table-wrap" style={{ marginTop: 8 }}>
      <table className="t">
        <thead>
          <tr>{cols.map((c) => <th key={c} scope="col" style={{ width: `${100 / cols.length}%` }}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>{cols.map((c) => <td key={c} className="num">{String(r[c] ?? '')}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
