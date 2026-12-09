// Навігація за адресою після «#»: #/overview, #/invoices/42, #/analytics?product=BUTTER.
// Посилання на конкретну накладну можна скопіювати й надіслати — відкриється та сама сторінка.
import { useEffect, useState } from 'react'

export type Page = 'overview' | 'contracts' | 'invoices' | 'analytics' | 'agent'
export const PAGES: Page[] = ['overview', 'contracts', 'invoices', 'analytics', 'agent']

export type Route = { page: Page; id: string | null; params: URLSearchParams }

export function parseRoute(hash: string): Route {
  const [path, search = ''] = hash.replace(/^#\/?/, '').split('?')
  const [first, second] = path.split('/')
  const page = (PAGES as string[]).includes(first) ? (first as Page) : 'overview'
  return { page, id: second || null, params: new URLSearchParams(search) }
}

export function href(page: Page, id?: string | number | null, params?: Record<string, string>): string {
  const q = params ? new URLSearchParams(params).toString() : ''
  return `#/${page}${id !== undefined && id !== null ? `/${id}` : ''}${q ? `?${q}` : ''}`
}

export function navigate(to: string): void {
  window.location.hash = to.replace(/^#/, '')
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  useEffect(() => {
    const onChange = () => {
      setRoute(parseRoute(window.location.hash))
      window.scrollTo({ top: 0 })
    }
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
