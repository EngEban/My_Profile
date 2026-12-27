import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowUpRight, ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, mediaUrl, type PageResult, type PublicItem } from '../../api/client'
import { localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'

type Kind = 'projects' | 'research' | 'articles'
const copy = {
  projects: { title: 'Projects', subtitle: 'A selection of applications, platforms and engineering work.', arTitle: 'المشاريع', arSubtitle: 'مجموعة من التطبيقات والأنظمة والأعمال الهندسية.' },
  research: { title: 'Research', subtitle: 'Technical investigations, experiments and research notes.', arTitle: 'الأبحاث', arSubtitle: 'دراسات تقنية وتجارب وملاحظات بحثية.' },
  articles: { title: 'Writing', subtitle: 'Articles, tutorials and ideas from the engineering journey.', arTitle: 'المقالات', arSubtitle: 'مقالات ودروس وأفكار من رحلة هندسة البرمجيات.' },
}
const PAGE_SIZE = 12

export default function PublicCollection({ kind }: { kind: Kind }) {
  const { language, pathFor } = useSite()
  const ar = language === 'ar'
  const [items, setItems] = useState<PublicItem[]>([])
  const [total, setTotal] = useState(0)
  const [availableCategories, setAvailableCategories] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true)
    setError('')
    try {
      const { data } = await api.get<PageResult<PublicItem>>(`/public/${kind}`, {
        params: { page, page_size: PAGE_SIZE, search: search.trim() || undefined, category: category || undefined },
        signal,
      })
      setItems(data.items || [])
      setTotal(data.total || 0)
      setAvailableCategories(data.categories || [])
    } catch (err) {
      if ((err as { code?: string })?.code === 'ERR_CANCELED') return
      setError(err instanceof Error ? err.message : (ar ? 'تعذر تحميل المحتوى.' : 'Unable to load content.'))
      setItems([])
      setTotal(0)
      setAvailableCategories([])
    } finally {
      setLoading(false)
    }
  }, [ar, category, kind, page, search])
  useEffect(() => { const controller = new AbortController(); const timer = setTimeout(() => void load(controller.signal), search ? 300 : 0); return () => { clearTimeout(timer); controller.abort() } }, [load, search])
  const categories = useMemo(() => availableCategories, [availableCategories])
  const meta = copy[kind]
  useSeo({ title: ar ? meta.arTitle : meta.title, description: ar ? meta.arSubtitle : meta.subtitle })
  const target = kind === 'articles' ? '/blog' : `/${kind}`
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return <div className="public-page public-container collection-page"><div className="public-page-heading"><span className="eyebrow">{kind === 'projects' ? 'SELECTED WORK' : kind === 'research' ? 'RESEARCH LIBRARY' : 'TECHNICAL WRITING'}</span><h1>{ar ? meta.arTitle : meta.title}<span>.</span></h1><p>{ar ? meta.arSubtitle : meta.subtitle}</p></div>
    <div className="collection-controls"><div className="collection-search"><Search size={17} /><input aria-label={ar ? 'البحث في المحتوى' : 'Search content'} placeholder={ar ? 'ابحث في المحتوى...' : `Search ${meta.title.toLowerCase()}…`} value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} /></div><div className="collection-categories"><button className={!category ? 'active' : ''} onClick={() => { setCategory(''); setPage(1) }}>{ar ? 'الكل' : 'All'}</button>{categories.map(item => <button className={category === item ? 'active' : ''} key={item} onClick={() => { setCategory(item); setPage(1) }}>{item}</button>)}</div></div>
    {error && <div className="public-error-panel" role="alert"><strong>{ar ? 'لم نتمكن من تحميل المحتوى' : 'We could not load this content'}</strong><p>{error}</p><button className="button button-outline" onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div>}
    {loading ? <div className="collection-skeleton-grid" aria-label={ar ? 'جار تحميل المحتوى' : 'Loading content'}>{Array.from({ length: 3 }, (_, index) => <div className="collection-skeleton" key={index}><span /><i /><i /><i /></div>)}</div> : !error && items.length ? <><div className="collection-grid">{items.map(item => <Link className={`collection-card ${kind === 'articles' ? 'article-collection-card' : ''}`} to={pathFor(`${target}/${encodeURIComponent(item.slug)}`)} key={item.id}><div className="collection-card-cover">{item.cover_media ? <img src={mediaUrl(String(item.cover_media))} srcSet={String(item.cover_media_srcset || '') || undefined} sizes="(max-width: 720px) 100vw, 480px" alt={String(item.cover_media_alt || localized(item, 'title', language))} loading="lazy" decoding="async" /> : <div className="collection-cover-placeholder"><span>{kind === 'projects' ? 'ENGINEERING / BUILD' : kind === 'research' ? 'RESEARCH / EXPLORE' : 'NOTES / IDEAS'}</span></div>}<span className="collection-card-open"><ArrowUpRight size={16} /></span></div><div className="collection-card-body"><div className="collection-card-meta"><span>{item.category || 'General'}</span><span>{kind === 'articles' ? `${item.reading_time || 1} min read` : String(item.publication_date || item.project_status || '')}</span></div><h2>{localized(item, 'title', language)}</h2><p>{localized(item, kind === 'projects' ? 'excerpt' : kind === 'research' ? 'abstract' : 'excerpt', language) || localized(item, 'description', language).slice(0, 190)}</p>{kind === 'projects' && <div className="tech-row">{(item.technologies || []).slice(0, 4).map(tech => <span key={tech}>{tech}</span>)}</div>}<div className="collection-read-link">{ar ? 'عرض التفاصيل' : 'Read more'} <ArrowUpRight size={14} /></div></div></Link>)}</div>
      {pages > 1 && <nav className="public-pagination" aria-label={ar ? 'صفحات المحتوى' : 'Content pages'}><button disabled={page <= 1} onClick={() => setPage(current => current - 1)}><ChevronRight size={16} /> {ar ? 'السابق' : 'Previous'}</button><span>{ar ? `صفحة ${page} من ${pages}` : `Page ${page} of ${pages}`} · {total} {ar ? 'عنصر' : 'items'}</span><button disabled={page >= pages} onClick={() => setPage(current => current + 1)}>{ar ? 'التالي' : 'Next'} <ChevronLeft size={16} /></button></nav>}
    </> : !error ? <div className="public-empty"><strong>{ar ? 'لا يوجد محتوى منشور هنا بعد.' : 'Nothing published here yet.'}</strong><p>{ar ? 'سيظهر المحتوى هنا عند نشره من لوحة التحكم.' : 'Published content will appear here once it is added through the admin dashboard.'}</p></div> : null}
  </div>
}
