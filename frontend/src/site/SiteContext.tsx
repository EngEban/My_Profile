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
  const fallback = item[key]
  return typeof preferred === 'string' && preferred.trim()
    ? preferred
    : typeof fallback === 'string' ? fallback : ''
}
