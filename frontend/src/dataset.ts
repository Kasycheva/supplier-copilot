// Який набір даних зараз відкрито (компанія з власною мовою документів, валютою й ставками ПДВ).
// Вибір пам'ятається в браузері й надсилається з кожним запитом заголовком X-Dataset.
// Документи в панелі відкриваються як звичайні посилання (без заголовків), тому набір додається до адреси.
import { useSyncExternalStore } from 'react'

const KEY = 'dataset'
const listeners = new Set<() => void>()

function read(): string | null {
  try {
    return localStorage.getItem(KEY)
  } catch {
    return null
  }
}

// Посилання на конкретний набір: https://…/?dataset=en (зручно показати колезі або зробити знімок екрана)
function fromAddress(): string | null {
  const code = new URLSearchParams(window.location.search).get('dataset')
  return code !== null && /^[a-z][a-z0-9_-]{1,15}$/.test(code) ? code : null
}

let current = fromAddress() ?? read()

export const getDataset = () => current

export function setDataset(code: string | null) {
  if (code === current) return
  current = code
  try {
    if (code) localStorage.setItem(KEY, code)
    else localStorage.removeItem(KEY)
  } catch {
    /* сховище недоступне — набір діє лише до перезавантаження */
  }
  listeners.forEach((l) => l())
}

/** Набір, який вибрано, або null (тоді сервер бере набір за замовчуванням). */
export function useDataset(): string | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    getDataset,
  )
}

/** Адреса з доданим набором: для посилань, які браузер відкриває сам (iframe, нова вкладка). */
export function withDataset(path: string): string {
  if (!current) return path
  return `${path}${path.includes('?') ? '&' : '?'}dataset=${encodeURIComponent(current)}`
}
