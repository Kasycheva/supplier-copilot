import { useEffect, useState, type ReactNode } from 'react'
import { I18nContext } from './context'
import { translate, type Lang } from './dictionaries'

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(() => {
    const fromAddress = new URLSearchParams(window.location.search).get('lang') // ?lang=en
    const saved = fromAddress ?? localStorage.getItem('lang')
    return saved === 'en' ? 'en' : 'uk'
  })
  useEffect(() => {
    localStorage.setItem('lang', lang)
    document.documentElement.lang = lang
  }, [lang])
  return (
    <I18nContext.Provider value={{ lang, setLang, t: (key, vars) => translate(lang, key, vars) }}>{children}</I18nContext.Provider>
  )
}
