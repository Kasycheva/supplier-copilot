// Контекст панелі документа: будь-яка кнопка може відкрити документ-джерело праворуч.
import { createContext, useContext } from 'react'

export type Doc = { id: number; title: string }

export const DocumentContext = createContext<(doc: Doc) => void>(() => {})

export const useOpenDocument = () => useContext(DocumentContext)
