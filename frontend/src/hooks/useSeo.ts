import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { useSite } from '../site/SiteContext'
import defaultSocialImage from '../assets/identity/portrait.webp'

type SeoOptions = {
  title?: string
  description?: string
  image?: string
  type?: 'website' | 'article'
  canonicalPath?: string
  structuredData?: Record<string, unknown> | null
  noIndex?: boolean
}

/** Plain-text meta description: strip Markdown/HTML syntax from CMS text. */
export const stripMarkdown = (value: string): string => value
  .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
  .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
  .replace(/<[^>]+>/g, ' ')
  .replace(/^[#>*+\-\s]+/gm, ' ')
  .replace(/[*_`~]+/g, '')
  .replace(/\s+/g, ' ')
  .trim()
  .slice(0, 300)

function ensureMeta(attribute: 'name' | 'property', key: string, value: string) {
  let element = document.head.querySelector<HTMLMetaElement>(`meta[${attribute}="${key}"]`)
  if (!element) {
    element = document.createElement('meta')
    element.setAttribute(attribute, key)
    document.head.appendChild(element)
  }
  element.content = value
}

function ensureLink(rel: string, href: string, hreflang?: string) {
  const selector = hreflang ? `link[rel="${rel}"][hreflang="${hreflang}"]` : `link[rel="${rel}"]`
  let element = document.head.querySelector<HTMLLinkElement>(selector)
  if (!element) {
    element = document.createElement('link')
    element.rel = rel
    if (hreflang) element.hreflang = hreflang
    document.head.appendChild(element)
  }
  element.href = href
}

export function useSeo(options: SeoOptions = {}) {
  const location = useLocation()
  const { language, seoDefaults, siteTitle, pathFor } = useSite()

  useEffect(() => {
    const baseTitle = seoDefaults?.title || siteTitle || 'Personal Portfolio'
    const pageTitle = options.title ? `${options.title} | ${baseTitle}` : baseTitle
    const description = stripMarkdown(options.description || seoDefaults?.description || 'Software engineering projects, applied AI research and technical writing.')
    const canonicalBase = seoDefaults?.canonical_url?.replace(/\/$/, '')
    const canonicalPath = options.canonicalPath || location.pathname.replace(/^\/(ar|en)(?=\/|$)/, '') || '/'
    const canonical = `${canonicalBase || window.location.origin}${pathFor(canonicalPath)}`
    const otherLanguage = language === 'ar' ? 'en' : 'ar'
    const alternateCanonical = `${canonicalBase || window.location.origin}/${otherLanguage}${canonicalPath === '/' ? '' : canonicalPath}`
    const rawImage = options.image || defaultSocialImage
    const image = rawImage.startsWith('http') ? rawImage : `${window.location.origin}${rawImage.startsWith('/') ? '' : '/'}${rawImage}`

    document.title = pageTitle
    document.documentElement.lang = language
    document.documentElement.dir = language === 'ar' ? 'rtl' : 'ltr'
    ensureMeta('name', 'description', description)
    ensureMeta('name', 'robots', options.noIndex ? 'noindex, nofollow' : 'index, follow')
    ensureMeta('property', 'og:title', pageTitle)
    ensureMeta('property', 'og:description', description)
    ensureMeta('property', 'og:type', options.type || 'website')
    ensureMeta('property', 'og:url', canonical)
    ensureMeta('name', 'twitter:card', image ? 'summary_large_image' : 'summary')
    ensureMeta('name', 'twitter:title', pageTitle)
    ensureMeta('name', 'twitter:description', description)
    ensureMeta('property', 'og:image', image)
    ensureMeta('name', 'twitter:image', image)
    ensureLink('canonical', canonical)
    ensureLink('alternate', canonical, language)
    ensureLink('alternate', alternateCanonical, otherLanguage)
    ensureLink('alternate', `${canonicalBase || window.location.origin}/en${canonicalPath === '/' ? '' : canonicalPath}`, 'x-default')

    const jsonLdId = 'portfolio-page-structured-data'
    let jsonLd = document.getElementById(jsonLdId) as HTMLScriptElement | null
    if (options.structuredData) {
      if (!jsonLd) {
        jsonLd = document.createElement('script')
        jsonLd.id = jsonLdId
        jsonLd.type = 'application/ld+json'
        document.head.appendChild(jsonLd)
      }
      jsonLd.textContent = JSON.stringify(options.structuredData)
    } else if (jsonLd) {
      jsonLd.remove()
    }
  }, [language, location.pathname, options.title, options.description, options.image, options.type, options.canonicalPath, options.structuredData, options.noIndex, seoDefaults, siteTitle, pathFor])
}
