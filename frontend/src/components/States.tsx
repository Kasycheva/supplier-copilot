// Стани завантаження, помилки й порожнього результату — однакові на всіх екранах.
import type { ReactNode } from 'react'
import type { ApiError } from '../api'
import { useI18n } from '../i18n'

export function Loading({ rows = 3 }: { rows?: number }) {
  const { t } = useI18n()
  return (
    <div role="status" aria-live="polite" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <span className="visually-hidden">{t('common.loading')}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" style={{ width: `${90 - i * 12}%` }} />
      ))}
    </div>
  )
}

export function ErrorBox({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const { t } = useI18n()
  return (
    <div role="alert" className="state error">
      <p style={{ margin: '0 0 12px' }}>
        {t('common.error')} {error.message}
      </p>
      {onRetry && (
        <button type="button" className="btn secondary" onClick={onRetry}>
          {t('common.retry')}
        </button>
      )}
    </div>
  )
}

export function Empty({ children }: { children?: ReactNode }) {
  const { t } = useI18n()
  return <p className="state">{children ?? t('common.empty')}</p>
}

/** Показує завантаження, помилку або вміст — щоб кожен екран не повторював одне й те саме. */
export function Async<T>({
  state,
  children,
  rows,
}: {
  state: { data: T | null; error: ApiError | null; loading: boolean; reload: () => void }
  children: (data: T) => ReactNode
  rows?: number
}) {
  if (state.error) return <ErrorBox error={state.error} onRetry={state.reload} />
  if (state.loading || state.data === null) return <Loading rows={rows} />
  return <>{children(state.data)}</>
}
