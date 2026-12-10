// Панель праворуч: відкриває документ-джерело (накладну, акт, договір), не залишаючи сторінку.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { withDataset } from '../dataset'
import { useI18n } from '../i18n'
import { DocumentContext, useOpenDocument, type Doc } from './documents'

export function DocumentProvider({ children }: { children: ReactNode }) {
  const [doc, setDoc] = useState<Doc | null>(null)
  return (
    <DocumentContext.Provider value={setDoc}>
      {children}
      {doc && <DocumentPanel doc={doc} onClose={() => setDoc(null)} />}
    </DocumentContext.Provider>
  )
}

function DocumentPanel({ doc, onClose }: { doc: Doc; onClose: () => void }) {
  const { t } = useI18n()
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const url = withDataset(`/api/documents/${doc.id}`)
  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={doc.title}>
        <div className="drawer-head">
          <strong>{doc.title}</strong>
          <div style={{ display: 'flex', gap: 8 }}>
            <a className="btn secondary" href={url} target="_blank" rel="noreferrer">
              {t('common.open')}
            </a>
            <button ref={closeRef} type="button" className="btn" onClick={onClose}>
              {t('common.close')}
            </button>
          </div>
        </div>
        <iframe src={url} title={doc.title} />
      </aside>
    </>
  )
}

/** Кнопка-посилання на документ. Без id (документа немає) — просто текст. */
export function DocLink({ id, title, children }: { id: number | null | undefined; title: string; children: ReactNode }) {
  const open = useOpenDocument()
  if (!id) return <>{children}</>
  return (
    <button type="button" className="linklike" onClick={() => open({ id, title })}>
      {children}
    </button>
  )
}
