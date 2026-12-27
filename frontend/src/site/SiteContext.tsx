import { createContext, useContext } from 'react'

export type Language = 'en' | 'ar'
type SeoDefaults = { title?: string; description?: string; canonical_url?: string }
type SiteContextType = {
  language: Language
  setLanguage: (language: Language) => void
  pathFor: (path: string) => string
  seoDefaults?: SeoDefaults
  siteTitle?: string
}

export const SiteContext = createContext<SiteContextType>({
  language: 'en',
  setLanguage: () => undefined,
  pathFor: (path) => path || '/',
})

export const useSite = () => useContext(SiteContext)

export const localized = (item: Record<string, unknown>, key: string, language: Language): string => {
  const preferred = language === 'ar' ? item[`${key}_ar`] : item[key]
  const fallback = language === 'ar' ? item[key] : item[`${key}_ar`]
  return typeof preferred === 'string' && preferred.trim()
    ? preferred
    : typeof fallback === 'string' ? fallback : ''
}

export const formatDate = (value: string | undefined, language: Language): string => {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(language === 'ar' ? 'ar' : 'en', { dateStyle: 'medium' }).format(date)
}
export const readingMinutes = (item: Record<string, unknown>, language: Language): number => {
  const text = localized(item, 'content', language) || localized(item, 'excerpt', language)
  const words = text.trim() ? text.trim().split(/\s+/).length : 0
  return Math.max(1, Math.round(words / 200))
}
