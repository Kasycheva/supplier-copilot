// Запрос к бэкенду: работает ли сервер.
// Тип повторяет схему HealthResponse из backend/src/supplier_copilot/api/main.py

export type Health = {
  status: string
  app: string
  environment: string
}

export async function fetchHealth(): Promise<Health> {
  const response = await fetch('/api/health')
  if (!response.ok) {
    throw new Error(`Сервер ответил ошибкой ${response.status}`)
  }
  return (await response.json()) as Health
}
