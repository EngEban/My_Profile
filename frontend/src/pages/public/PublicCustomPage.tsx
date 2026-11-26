import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { api, ApiError, type PublicItem } from '../../api/client'
import { localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'
import { PageBlocks, type CustomPageBlock } from '../PageBlocks'

type CustomPageData = PublicItem & {
  title: string; title_ar?: string; excerpt?: string; excerpt_ar?: string
  blocks: CustomPageBlock[]; seo_title?: string; seo_description?: string; social_image?: string
}

export default function PublicCustomPage() {
  const { slug = '' } = useParams()
  const { language, pathFor } = useSite()
  const ar = language === 'ar'
  const [page, setPage] = useState<CustomPageData | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const load = useCallback(async () => {
    setPage(null); setError(null)
    try {
      const response = await api.get<CustomPageData>(`/public/pages/${encodeURIComponent(slug)}`)
      setPage(response.data)
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(err instanceof Error ? err.message : 'Request failed'))
    }
  }, [slug])
  useEffect(() => { void load() }, [load])
  useSeo({
    title: page ? page.seo_title || localized(page as Record<string, unknown>, 'title', language) : '',
    description: page ? page.seo_description || localized(page as Record<string, unknown>, 'excerpt', language) : '',
    image: page?.social_image || '',
    canonicalPath: `/pages/${slug}`,
    structuredData: page ? { '@context': 'https://schema.org', '@type': 'WebPage', name: localized(page as Record<string, unknown>, 'title', language), description: localized(page as Record<string, unknown>, 'excerpt', language), url: typeof window !== 'undefined' ? window.location.href : undefined } : null,
  })

  if (error) {
    const missing = error.status === 404
    return <div className="public-container public-error" role="alert"><span className="eyebrow">{missing ? '404 / NOT FOUND' : 'CONNECTION ERROR'}</span><h1>{missing ? (ar ? 'الصفحة غير موجودة.' : 'Page not found.') : (ar ? 'تعذر تحميل الصفحة.' : 'This page could not be loaded.')}</h1><p>{missing ? (ar ? 'قد تكون الصفحة حُذفت أو لم تُنشر.' : 'This page may have been removed or is not published.') : (ar ? 'تحقق من الاتصال وحاول مرة أخرى.' : 'Check your connection and retry.')}</p>{!missing && <button className="button button-outline" onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button>}<Link to={pathFor('/')} className="button button-dark"><ArrowLeft size={15} />{ar ? 'الرئيسية' : 'Back home'}</Link></div>
  }
  if (!page) return <div className="public-loading" role="status"><span className="spinner" /> {ar ? 'جارٍ تحميل الصفحة...' : 'Loading page…'}</div>

  return <article className="public-page custom-public-page">
    <header className="custom-page-hero public-container"><span className="eyebrow">{ar ? 'صفحة' : 'CUSTOM PAGE'}</span><h1>{localized(page as Record<string, unknown>, 'title', language)}</h1>{localized(page as Record<string, unknown>, 'excerpt', language) && <p>{localized(page as Record<string, unknown>, 'excerpt', language)}</p>}</header>
    <main className="public-container custom-page-content"><PageBlocks blocks={page.blocks || []} language={language} /></main>
  </article>
}
