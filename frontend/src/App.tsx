import { useApi, type AppConfig } from './api'
import { DocumentProvider } from './components/DocumentPanel'
import { Layout } from './components/Layout'
import { I18nProvider } from './i18n'
import { Agent } from './pages/Agent'
import { Analytics } from './pages/Analytics'
import { Contracts } from './pages/Contracts'
import { Invoices } from './pages/Invoices'
import { Overview } from './pages/Overview'
import { useRoute } from './router'

function Screens() {
  const route = useRoute()
  const config = useApi<AppConfig>('/api/config')
  return (
    <Layout page={route.page} config={config.data}>
      {route.page === 'overview' && <Overview />}
      {route.page === 'contracts' && <Contracts params={route.params} />}
      {route.page === 'invoices' && <Invoices id={route.id} config={config.data} params={route.params} />}
      {route.page === 'analytics' && <Analytics params={route.params} />}
      {route.page === 'agent' && <Agent params={route.params} />}
    </Layout>
  )
}

export default function App() {
  return (
    <I18nProvider>
      <DocumentProvider>
        <Screens />
      </DocumentProvider>
    </I18nProvider>
  )
}
