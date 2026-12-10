import type { Lang } from './dictionaries'

// ---------- числа й дати ----------

const locale = (lang: Lang) => (lang === 'uk' ? 'uk-UA' : 'en-GB')

export function money(value: number | string, lang: Lang, currency = 'UAH'): string {
  const n = typeof value === 'string' ? Number(value) : value
  const digits = { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  // Гривня за звичаєм пишеться словом; решта валют — стандартним форматом мови (€1,150.50 / 1 150,50 €)
  if (currency === 'UAH') {
    const text = new Intl.NumberFormat(locale(lang), digits).format(n)
    return lang === 'uk' ? `${text} грн` : `UAH ${text}`
  }
  return new Intl.NumberFormat(locale(lang), { style: 'currency', currency, ...digits }).format(n)
}

export function amount(value: number | string, lang: Lang, digits = 2): string {
  const n = typeof value === 'string' ? Number(value) : value
  return new Intl.NumberFormat(locale(lang), { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n)
}

export function date(value: string, lang: Lang): string {
  return new Intl.DateTimeFormat(locale(lang), { day: '2-digit', month: '2-digit', year: 'numeric' }).format(new Date(value))
}

export function monthLabel(value: string, lang: Lang, style: 'short' | 'long' = 'short'): string {
  const [y, m] = value.slice(0, 7).split('-').map(Number)
  return new Intl.DateTimeFormat(locale(lang), { month: style, year: style === 'long' ? 'numeric' : undefined }).format(
    new Date(y, m - 1, 1),
  )
}

/** Велика сума з валютою коротко: «5,78 млн грн» / «€157.5k». */
export function compactMoney(value: number | string, lang: Lang, currency = 'UAH'): string {
  const text = compact(value, lang)
  if (currency === 'UAH') return `${text} ${lang === 'uk' ? 'грн' : 'UAH'}`
  const symbol = new Intl.NumberFormat(locale(lang), { style: 'currency', currency })
    .formatToParts(0)
    .find((p) => p.type === 'currency')?.value ?? currency
  return lang === 'uk' ? `${text} ${symbol}` : `${symbol}${text}`
}

/** Велика сума коротко: 5 782 145 → «5,78 млн» / «5.78 m». */
export function compact(value: number | string, lang: Lang): string {
  const n = typeof value === 'string' ? Number(value) : value
  if (Math.abs(n) >= 1_000_000) return `${amount(n / 1_000_000, lang)} ${lang === 'uk' ? 'млн' : 'm'}`
  if (Math.abs(n) >= 10_000) return `${amount(n / 1000, lang, 0)} ${lang === 'uk' ? 'тис.' : 'k'}`
  return amount(n, lang)
}
