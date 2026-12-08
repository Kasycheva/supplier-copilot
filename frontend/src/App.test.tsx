import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('App', () => {
  it('показывает, что сервер работает', async () => {
    // Подменяем fetch: тест не ходит на настоящий сервер
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ status: 'ok', app: 'Test App', environment: 'local' })),
      ),
    )

    render(<App />)

    expect(await screen.findByText(/Сервер работает/)).toBeInTheDocument()
  })

  it('показывает ошибку, если сервер не отвечает', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 500 })))

    render(<App />)

    expect(await screen.findByRole('alert')).toHaveTextContent('500')
  })
})
