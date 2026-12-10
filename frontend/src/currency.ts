// Валюта набору даних для форматування сум: береться з /api/config і доступна будь-якому екрану.
import { createContext, useContext } from 'react'

export const CurrencyContext = createContext<string>('UAH')

export const useCurrency = () => useContext(CurrencyContext)
