// Підключає зручні перевірки для тестів, наприклад toBeInTheDocument()
import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Прибираємо відмальоване після кожного тесту (без глобального режиму Vitest це потрібно явно)
afterEach(() => cleanup())
