import { useEffect } from 'react'
import { useApi, type AppConfig } from './api'
import { DocumentProvider } from './components/DocumentPanel'
import { Layout } from './components/Layout'
import { CurrencyContext } from './currency'
import { setDataset, useDataset } from './dataset'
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
  const dataset = useDataset()
  // Збережений набір більше недоступний на сервері — повертаємось до набору за замовчуванням
  useEffect(() => {
    if (config.error && dataset) setDataset(null)
  }, [config.error, dataset])
  return (
    <CurrencyContext.Provider value={config.data?.currency ?? 'UAH'}>
      <Layout page={route.page} config={config.data}>
        {route.page === 'overview' && <Overview />}
        {route.page === 'contracts' && <Contracts params={route.params} />}
        {route.page === 'invoices' && <Invoices id={route.id} config={config.data} params={route.params} />}
        {route.page === 'analytics' && <Analytics params={route.params} />}
        {route.page === 'agent' && <Agent params={route.params} />}
      </Layout>
    </CurrencyContext.Provider>
  )
}

export default function App() {
  // Зміна набору перемонтовує екрани: усі дані завантажуються заново вже для нового набору
  const dataset = useDataset()
  return (
    <I18nProvider>
      <DocumentProvider key={dataset ?? 'default'}>
        <Screens />
      </DocumentProvider>
    </I18nProvider>
  )
}
