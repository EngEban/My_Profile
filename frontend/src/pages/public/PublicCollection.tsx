import { useEffect, useMemo, useState } from 'react'
import { ArrowUpRight, ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import { mediaUrl, type PublicItem } from '../../api/client'
import type { PublicPageResponse } from '../../api/generated'
import { queryKeys, useApiQuery } from '../../api/query'
import { formatDate, localized, projectStatusLabel, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'
import projectCover from '../../assets/identity/project-cover.webp'

type Kind = 'projects' | 'research' | 'articles'
const copy = {
  projects: { title: 'Projects', subtitle: 'A selection of applications, platforms and engineering work.', arTitle: 'المشاريع', arSubtitle: 'مجموعة من التطبيقات والأنظمة والأعمال الهندسية.' },
  research: { title: 'Research', subtitle: 'Technical investigations, experiments and research notes.', arTitle: 'الأبحاث', arSubtitle: 'دراسات تقنية وتجارب وملاحظات بحثية.' },
  articles: { title: 'Blog', subtitle: 'Articles, tutorials and ideas from the engineering journey.', arTitle: 'المدونة', arSubtitle: 'مقالات ودروس وأفكار من رحلة هندسة البرمجيات.' },
}
const PAGE_SIZE = 12

export default function PublicCollection({ kind }: { kind: Kind }) {
  const { language, pathFor } = useSite()
  const ar = language === 'ar'
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [category, setCategory] = useState('')
  const [page, setPage] = useState(1)
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search.trim()), search ? 300 : 0)
    return () => clearTimeout(timer)
  }, [search])
  const params = { page, page_size: PAGE_SIZE, search: debouncedSearch || undefined, category: category || undefined }
  const collectionQuery = useApiQuery<PublicPageResponse>(queryKeys.publicList(kind, params), `/public/${kind}`, { params, placeholderData: previous => previous })
  const items = (collectionQuery.data?.items || []) as PublicItem[]
  const total = collectionQuery.data?.total || 0
  const availableCategories = collectionQuery.data?.categories || []
  const loading = collectionQuery.isPending
  const error = collectionQuery.error?.message || ''
  const load = () => collectionQuery.refetch()
  const categories = useMemo(() => availableCategories, [availableCategories])
  const meta = copy[kind]
  useSeo({ title: ar ? meta.arTitle : meta.title, description: ar ? meta.arSubtitle : meta.subtitle })
  const target = kind === 'articles' ? '/blog' : `/${kind}`
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return <div className="public-page public-container collection-page" aria-busy={collectionQuery.isFetching}><div className="public-page-heading"><h1>{ar ? meta.arTitle : meta.title}</h1></div>
    <div className="collection-controls"><div className="collection-search"><Search size={17} /><input aria-label={ar ? 'البحث في المحتوى' : 'Search content'} placeholder={ar ? 'ابحث في المحتوى...' : `Search ${meta.title.toLowerCase()}…`} value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} /></div>{categories.length > 0 && <div className="collection-categories"><button className={!category ? 'active' : ''} onClick={() => { setCategory(''); setPage(1) }}>{ar ? 'الكل' : 'All'}</button>{categories.map(item => <button className={category === item ? 'active' : ''} key={item} onClick={() => { setCategory(item); setPage(1) }}>{item}</button>)}</div>}</div>
    {error && <div className="public-error-panel" role="alert"><strong>{items.length ? (ar ? 'تعذر تحديث المحتوى؛ المعروض هو آخر نسخة محمّلة.' : 'Could not refresh; showing the last loaded content.') : (ar ? 'لم نتمكن من تحميل المحتوى' : 'We could not load this content')}</strong><p>{error}</p><button className="button button-outline" onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div>}
    {loading && !items.length ? <div className="collection-skeleton-grid" aria-label={ar ? 'جار تحميل المحتوى' : 'Loading content'}>{Array.from({ length: 3 }, (_, index) => <div className="collection-skeleton" key={index}><span /><i /><i /><i /></div>)}</div> : items.length ? <><div className="collection-grid">{items.map(item => <Link className={`collection-card ${kind === 'articles' ? 'article-collection-card' : ''}`} to={pathFor(`${target}/${encodeURIComponent(item.slug)}`)} key={item.id}><div className="collection-card-cover">{item.cover_media ? <img src={mediaUrl(String(item.cover_media))} srcSet={String(item.cover_media_srcset || '') || undefined} sizes="(max-width: 720px) 100vw, 480px" alt={String(item.cover_media_alt || localized(item, 'title', language))} loading="lazy" decoding="async" /> : kind === 'projects' ? <img src={projectCover} alt="" loading="lazy" decoding="async" /> : <div className="collection-cover-placeholder" aria-hidden="true" />}<span className="collection-card-open"><ArrowUpRight size={16} /></span></div><div className="collection-card-body"><div className="collection-card-meta"><span>{item.category || 'General'}</span><span>{kind === 'articles' ? `${item.reading_time || 1} ${ar ? 'دقيقة قراءة' : 'min read'}` : item.publication_date ? formatDate(String(item.publication_date), language) : projectStatusLabel(item.project_status, language)}</span></div><h2>{localized(item, 'title', language)}</h2><p>{localized(item, kind === 'projects' ? 'excerpt' : kind === 'research' ? 'abstract' : 'excerpt', language) || localized(item, 'description', language).slice(0, 190)}</p>{kind === 'projects' && <div className="tech-row">{(item.technologies || []).slice(0, 4).map(tech => <span key={tech}>{tech}</span>)}{(item.technologies || []).length > 4 && <span className="tech-more" dir="ltr">+{(item.technologies || []).length - 4}</span>}</div>}<div className="collection-read-link">{ar ? 'عرض التفاصيل' : 'Read more'} <ArrowUpRight size={14} /></div></div></Link>)}</div>
      {pages > 1 && <nav className="public-pagination" aria-label={ar ? 'صفحات المحتوى' : 'Content pages'}><button disabled={page <= 1} onClick={() => setPage(current => current - 1)}>{ar ? <ChevronRight size={16} /> : <ChevronLeft size={16} />} {ar ? 'السابق' : 'Previous'}</button><span>{ar ? `صفحة ${page} من ${pages}` : `Page ${page} of ${pages}`} · {total} {ar ? 'عنصر' : 'items'}</span><button disabled={page >= pages} onClick={() => setPage(current => current + 1)}>{ar ? 'التالي' : 'Next'} {ar ? <ChevronLeft size={16} /> : <ChevronRight size={16} />}</button></nav>}
    </> : !error ? (debouncedSearch || category
      ? <div className="public-empty"><strong>{ar ? 'لا نتائج مطابقة.' : 'No matching results.'}</strong><p>{ar ? 'جرّب كلمة بحث أو تصنيفًا مختلفًا.' : 'Try a different search term or category.'}</p><button type="button" className="button button-outline" onClick={() => { setSearch(''); setCategory(''); setPage(1) }}>{ar ? 'مسح الفلاتر' : 'Clear filters'}</button></div>
      : <div className="public-empty"><strong>{ar ? 'لا يوجد محتوى منشور هنا بعد.' : 'Nothing published here yet.'}</strong><p>{ar ? 'سيظهر المحتوى الجديد هنا عند نشره.' : 'New content will appear here once it is published.'}</p></div>) : null}
  </div>
}
