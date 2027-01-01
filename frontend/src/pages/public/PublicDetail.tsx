import { ArrowLeft, ArrowUpRight, CalendarDays, Clock3, Download, ExternalLink, Layers3, Printer } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import Markdown from '../../components/Markdown'
import { mediaUrl, type PublicItem, safeHref } from '../../api/client'
import { queryKeys, useApiQuery } from '../../api/query'
import { formatDate, localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'
import projectCover from '../../assets/identity/project-cover.webp'

type Kind = 'projects' | 'research' | 'articles'
type DetailItem = PublicItem & {
  problem?: string; problem_ar?: string; solution?: string; solution_ar?: string
  contribution?: string; contribution_ar?: string; architecture?: string; architecture_ar?: string
  engineering_decisions?: string; engineering_decisions_ar?: string; challenges?: string; challenges_ar?: string
  results?: string; results_ar?: string; features?: string[]; gallery_media?: Array<{ id: number; url: string; filename: string; alt_text?: string; srcset?: string; width?: number; height?: number }>
  is_featured?: boolean; technologies?: string[]; tags?: string[]; references?: Array<{ label?: string; url?: string }>
  publication_date?: string; published_at?: string; completion_date?: string; reading_time?: number; author?: string
  methodology?: string; methodology_ar?: string; findings?: string; findings_ar?: string; pdf_media?: string; paper_url?: string; doi?: string
  github_url?: string; live_url?: string; video_url?: string; video_media?: string; documentation_url?: string; social_image?: string; cover_media_alt?: string; cover_media_srcset?: string; cover_media_width?: number; cover_media_height?: number; seo_title?: string; seo_description?: string
}

export function videoEmbedUrl(raw?: string): string | null {
  if (!raw) return null
  try {
    const url = new URL(raw)
    if (url.protocol !== 'https:') return null
    const host = url.hostname.toLowerCase()
    if (host === 'youtu.be') {
      const id = url.pathname.slice(1)
      return /^[\w-]{6,20}$/.test(id) ? `https://www.youtube-nocookie.com/embed/${id}` : null
    }
    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtube-nocookie.com', 'www.youtube-nocookie.com'].includes(host)) {
      const id = url.searchParams.get('v') || url.pathname.match(/^\/(?:embed|shorts)\/([\w-]{6,20})/)?.[1]
      return id && /^[\w-]{6,20}$/.test(id) ? `https://www.youtube-nocookie.com/embed/${id}` : null
    }
    if (['vimeo.com', 'www.vimeo.com', 'player.vimeo.com'].includes(host)) {
      const id = url.pathname.match(/(?:video\/)?(\d{5,})/)?.[1]
      return id ? `https://player.vimeo.com/video/${id}` : null
    }
    return null
  } catch { return null }
}

function stripDuplicateTitle(content: string, title: string): string {
  const lines = (content || '').split('\n')
  const first = lines.findIndex(line => line.trim())
  if (first < 0) return content
  const heading = lines[first].trim().replace(/^#{1,3}\s+/, '').trim()
  if (heading && title && heading.toLowerCase() === title.trim().toLowerCase()) {
    lines.splice(first, 1)
    return lines.join('\n').replace(/^\n+/, '')
  }
  return content
}

function ContentSection({ title, content }: { title: string; content: string }) {
  if (!content?.trim()) return null
  return <section className="case-study-section"><h2>{title}</h2><div className="case-study-copy"><Markdown>{content}</Markdown></div></section>
}

export default function PublicDetail({ kind }: { kind: Kind }) {
  const { slug = '' } = useParams()
  const { language, pathFor } = useSite()
  const ar = language === 'ar'
  const detailQuery = useApiQuery<DetailItem>(queryKeys.publicDetail(kind, slug), `/public/${kind}/${encodeURIComponent(slug)}`)
  const item = detailQuery.data || null
  const error = detailQuery.error
  const load = () => detailQuery.refetch()
  useSeo({ title: item ? (item.seo_title || localized(item, 'title', language)) : '', description: item ? (item.seo_description || localized(item, kind === 'research' ? 'abstract' : 'excerpt', language)) : '', image: item?.social_image || item?.cover_media || '', type: kind === 'articles' ? 'article' : 'website', structuredData: item ? { '@context': 'https://schema.org', '@type': kind === 'articles' ? 'Article' : kind === 'research' ? 'ScholarlyArticle' : 'CreativeWork', headline: localized(item as Record<string, unknown>, 'title', language), description: localized(item as Record<string, unknown>, kind === 'research' ? 'abstract' : 'excerpt', language), image: item.cover_media || undefined, datePublished: item.published_at || item.publication_date || undefined, author: item.author ? { '@type': 'Person', name: item.author } : undefined } : null })

  if (error) {
    const notFound = error.status === 404
    const backPath = kind === 'articles' ? '/blog' : `/${kind}`
    return <div className="public-container public-error" role="alert"><span className="eyebrow">{notFound ? '404 / NOT FOUND' : 'CONNECTION ERROR'}</span><h1>{notFound ? (ar ? 'المحتوى غير موجود.' : 'This page is unavailable.') : (ar ? 'تعذر تحميل الصفحة.' : 'This page could not be loaded.')}</h1><p>{notFound ? (ar ? 'قد يكون المحتوى قد نُقل أو لم يعد منشورًا.' : 'This content may have been moved or is no longer published.') : (ar ? 'تحقق من الاتصال ثم حاول مرة أخرى.' : 'Check your connection and try again.')}</p>{!notFound && <button type="button" className="button button-outline" onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button>}<Link to={pathFor(backPath)} className="button button-dark"><ArrowLeft size={16} /> {ar ? 'العودة للقائمة' : 'Back to collection'}</Link></div>
  }
  if (!item) return <div className="public-loading" role="status"><span className="spinner" /> {ar ? 'جارٍ تحميل المحتوى...' : 'Loading content…'}</div>

  const title = localized(item, 'title', language)
  const description = localized(item, kind === 'articles' ? 'content' : 'description', language)
  const gallery = item.gallery_media || []
  const collectionPath = kind === 'articles' ? '/blog' : `/${kind}`
  const projectSections = [
    [ar ? 'المشكلة' : 'The problem', localized(item, 'problem', language)],
    [ar ? 'الحل' : 'The solution', localized(item, 'solution', language)],
    [ar ? 'مساهمتي الفعلية' : 'My contribution', localized(item, 'contribution', language)],
    [ar ? 'المعمارية' : 'Architecture', localized(item, 'architecture', language)],
    [ar ? 'القرارات الهندسية' : 'Engineering decisions', localized(item, 'engineering_decisions', language)],
    [ar ? 'التحديات وكيف تعاملت معها' : 'Challenges & decisions', localized(item, 'challenges', language)],
    [ar ? 'النتائج' : 'Results', localized(item, 'results', language)],
  ] as Array<[string, string]>

  return <article className={`public-page detail-page ${kind === 'articles' ? 'article-detail-page' : ''}`}>
    <div className="public-container detail-container"><Link to={pathFor(collectionPath)} className="back-link"><ArrowLeft size={15} /> {ar ? 'العودة إلى القائمة' : `Back to ${kind === 'articles' ? 'writing' : kind}`}</Link>
      <header className="detail-header"><div className="detail-eyebrow"><span>{item.category || kind}</span>{item.is_featured && <span>{ar ? 'مميز' : 'FEATURED'}</span>}</div><h1>{title}</h1><p>{localized(item, kind === 'research' ? 'abstract' : 'excerpt', language) || localized(item, 'abstract', language) || ''}</p><div className="detail-meta">{kind === 'articles' && <span><Clock3 size={14} /> {item.reading_time || 1} {ar ? 'دقيقة قراءة' : 'min read'}</span>}{(item.publication_date || item.published_at || item.completion_date) && <span><CalendarDays size={14} /> {formatDate(item.publication_date || item.published_at || item.completion_date, language)}</span>}{item.author && <span>{ar ? 'بقلم' : 'By'} {item.author}</span>}</div></header>
      {(item.cover_media || kind === 'projects') && <div className="detail-cover">{item.cover_media ? <img src={mediaUrl(item.cover_media)} srcSet={item.cover_media_srcset || undefined} sizes="(max-width: 960px) 100vw, 960px" width={item.cover_media_width || undefined} height={item.cover_media_height || undefined} alt={String(item.cover_media_alt || title)} decoding="async" /> : <img src={projectCover} alt="" width={1280} height={720} decoding="async" />}</div>}
      {kind === 'projects' && item.video_media && <div className="detail-video"><video src={mediaUrl(item.video_media)} controls preload="metadata" playsInline poster={item.cover_media ? mediaUrl(item.cover_media) : undefined} style={{ width: '100%', height: '100%' }} /></div>}
      {kind === 'projects' && !item.video_media && videoEmbedUrl(item.video_url) && <div className="detail-video"><iframe src={videoEmbedUrl(item.video_url) || undefined} title={title} loading="lazy" sandbox="allow-scripts allow-same-origin allow-presentation" allow="accelerometer; encrypted-media; picture-in-picture" referrerPolicy="strict-origin-when-cross-origin" allowFullScreen /></div>}
      <div className="detail-content-layout"><div className="detail-content markdown-body" id="printable-content">
        {kind === 'projects' && <><ContentSection title={ar ? 'نظرة عامة' : 'Overview'} content={description || ''} />{projectSections.map(([sectionTitle, content]) => <ContentSection key={sectionTitle} title={sectionTitle} content={content} />)}{item.features?.length ? <section className="case-study-section"><h2>{ar ? 'الميزات الرئيسية' : 'Key features'}</h2><ul>{item.features.map(feature => <li key={feature}>{feature}</li>)}</ul></section> : null}</>}
        {kind === 'articles' && <Markdown>{stripDuplicateTitle(description || '', title)}</Markdown>}
        {kind === 'research' && <><ContentSection title={ar ? 'الملخص' : 'Abstract'} content={localized(item, 'abstract', language)} /><ContentSection title={ar ? 'الوصف الكامل' : 'Research overview'} content={description || ''} /><ContentSection title={ar ? 'المنهجية' : 'Methodology'} content={localized(item, 'methodology', language)} /><ContentSection title={ar ? 'النتائج الرئيسية' : 'Key findings'} content={localized(item, 'findings', language)} /></>}
      </div><aside className="detail-sidebar">
        {kind === 'articles' && (
          <div className="detail-side-block">
            <span className="eyebrow">{ar ? 'تحميل' : 'DOWNLOAD'}</span>
            {item.pdf_media && <a href={mediaUrl(item.pdf_media)} download className="detail-download-btn"><Download size={14} /> {ar ? 'تحميل المقال PDF' : 'Download article PDF'}</a>}
            <button type="button" onClick={() => window.print()} className="detail-download-btn">
              <Printer size={14} /> {ar ? 'تحميل المقال كـ PDF' : 'Save article as PDF'}
            </button>
          </div>
        )}
        {item.technologies?.length ? <div className="detail-side-block"><span className="eyebrow">{ar ? 'التقنيات' : 'TECHNOLOGIES'}</span><div className="detail-tags">{item.technologies.map(tech => <span key={tech}>{tech}</span>)}</div></div> : null}{item.tags?.length ? <div className="detail-side-block"><span className="eyebrow">TAGS</span><div className="detail-tags">{item.tags.map(tag => <span key={tag}>{tag}</span>)}</div></div> : null}
        {kind === 'projects' && (item.github_url || item.live_url || item.documentation_url) && <div className="detail-side-block detail-links">{item.github_url && <a href={safeHref(item.github_url)} target="_blank" rel="noreferrer">GitHub repository <ExternalLink size={14} /></a>}{item.live_url && <a href={safeHref(item.live_url)} target="_blank" rel="noreferrer">Live demo <ExternalLink size={14} /></a>}{item.documentation_url && <a href={safeHref(item.documentation_url)} target="_blank" rel="noreferrer">Documentation <ExternalLink size={14} /></a>}</div>}
        {kind === 'research' && (item.pdf_media || item.paper_url || item.doi || (Array.isArray(item.references) && item.references.length > 0)) && <div className="detail-side-block detail-links">{item.pdf_media && <a href={mediaUrl(item.pdf_media)} download><Download size={14} /> {ar ? 'تحميل البحث' : 'Download paper'}</a>}{item.paper_url && <a href={safeHref(item.paper_url)} target="_blank" rel="noreferrer">External paper <ExternalLink size={14} /></a>}{item.doi && <span>DOI: {item.doi}</span>}{Array.isArray(item.references) && item.references.length > 0 && <div className="reference-list"><strong>{ar ? 'المراجع' : 'References'}</strong>{(item.references as Array<{ label?: string; url?: string }>).map((ref, index) => <a key={`${ref.url}-${index}`} href={safeHref(ref.url)} target="_blank" rel="noreferrer">{ref.label || ref.url} <ArrowUpRight size={12} /></a>)}</div>}</div>}
        {kind === 'articles' && item.seo_description && <div className="detail-side-block"><span className="eyebrow">ABOUT THIS ARTICLE</span><p>{item.seo_description}</p></div>}
      </aside></div>
      {gallery.length > 0 && <div className="detail-gallery"><span className="eyebrow">{ar ? 'معرض الصور' : 'PROJECT GALLERY'}</span><div>{gallery.map(asset => <a key={asset.id} href={mediaUrl(asset.url)} target="_blank" rel="noreferrer"><img src={mediaUrl(asset.url)} srcSet={asset.srcset || undefined} sizes="(max-width: 720px) 100vw, 480px" width={asset.width || undefined} height={asset.height || undefined} alt={asset.alt_text || asset.filename || title} loading="lazy" decoding="async" /></a>)}</div></div>}
      {kind === 'projects' && <div className="case-study-footer"><Layers3 size={18} /><span>{ar ? 'تفاصيل المشروع مبنية على المعلومات التي أضافها صاحب الموقع.' : 'This case study reflects the project details provided by the portfolio owner.'}</span></div>}
    </div>
  </article>
}