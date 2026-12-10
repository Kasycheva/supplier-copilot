// Усе про мову інтерфейсу: словники, форматування чисел і дат, контекст.
export { useI18n } from './context'
export { dictionaries, translate, type Key, type Lang } from './dictionaries'
export { amount, compact, compactMoney, date, money, monthLabel } from './format'
export { I18nProvider } from './Provider'
