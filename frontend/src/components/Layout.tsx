import type { ReactNode } from 'react'
import type { AppConfig } from '../api'
import { setDataset } from '../dataset'
import { useI18n, type Key, type Lang } from '../i18n'
import { href, PAGES, type Page } from '../router'

export function Layout({ page, config, children }: { page: Page; config: AppConfig | null; children: ReactNode }) {
  const { t, lang, setLang } = useI18n()
  return (
    <div className="app">
      <nav className="nav" aria-label={t('nav.overview')}>
        <div className="nav-brand">
          <b>Supplier Copilot</b>
          <span>
            {config ? `${config.company} · ${config.currency}` : '…'} · {t('nav.subtitle')}
          </span>
        </div>
        {PAGES.map((p) => (
          <a key={p} href={href(p)} aria-current={p === page ? 'page' : undefined}>
            {t(`nav.${p}` as Key)}
          </a>
        ))}
        <div className="nav-bottom">
          <div className="nav-group">
            <span className="nav-label" aria-hidden="true">{t('nav.languageShort')}</span>
            <div className="lang" role="group" aria-label={t('nav.language')}>
              {(['uk', 'en'] as Lang[]).map((l) => (
                <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)}>
                  {l === 'uk' ? 'UA' : 'EN'}
                </button>
              ))}
            </div>
          </div>
          {config && config.datasets.length > 1 && (
            <div className="nav-group">
              <span className="nav-label" aria-hidden="true">{t('nav.datasetShort')}</span>
              <div className="lang datasets" role="group" aria-label={t('nav.dataset')}>
                {config.datasets.map((d) => (
                  <button
                    key={d.code}
                    type="button"
                    aria-pressed={config.dataset === d.code}
                    onClick={() => {
                      setLang(d.language) // інтерфейс одразу мовою документів набору; потім її можна змінити
                      setDataset(d.code)
                    }}
                  >
                    {d.company}
                  </button>
                ))}
              </div>
            </div>
          )}
          {config?.contact_url && (
            <a className="btn" href={config.contact_url} target="_blank" rel="noreferrer" style={{ color: '#fff' }}>
              {t('contact.button')}
            </a>
          )}
        </div>
      </nav>
      <main className="main" id="main">
        {children}
      </main>
    </div>
  )
}

export function PageHead({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {action}
    </div>
  )
}

const ICON: Record<string, string> = { good: '▲', bad: '▼', neutral: '•' }

/** Оцінка зміни: значок + слово (колір ніколи не єдина ознака). */
export function Assessment({ value }: { value: 'good' | 'bad' | 'neutral' }) {
  const { t } = useI18n()
  return (
    <span className={`badge ${value}`}>
      <span aria-hidden="true">{ICON[value]}</span>
      {t(`assess.${value}` as Key)}
    </span>
  )
}
