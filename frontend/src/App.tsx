import { useEffect, useState } from 'react'
import { fetchHealth, type Health } from './api/health'
import './App.css'

type State =
  | { kind: 'loading' }
  | { kind: 'ok'; health: Health }
  | { kind: 'error'; message: string }

function App() {
  const [state, setState] = useState<State>({ kind: 'loading' })

  useEffect(() => {
    fetchHealth()
      .then((health) => setState({ kind: 'ok', health }))
      .catch((error: unknown) =>
        setState({ kind: 'error', message: error instanceof Error ? error.message : String(error) }),
      )
  }, [])

  return (
    <main className="page">
      <h1>Supplier Intelligence Copilot</h1>
      <p className="subtitle">Этап 0: проверка связи фронтенда и бэкенда</p>

      {state.kind === 'loading' && <p role="status">Проверяю сервер…</p>}
      {state.kind === 'ok' && (
        <p role="status" className="ok">
          ✅ Сервер работает: {state.health.app} ({state.health.environment})
        </p>
      )}
      {state.kind === 'error' && (
        <p role="alert" className="error">
          ❌ Сервер не отвечает: {state.message}
        </p>
      )}
    </main>
  )
}

export default App
