import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeHighlight from 'rehype-highlight'
import { ArrowUpRight } from 'lucide-react'
import { safeHref } from '../api/client'
import type { Language } from '../site/SiteContext'

export type CustomPageBlock = {
  id?: string
  type: 'heading' | 'text' | 'image' | 'button' | 'callout' | 'features'
  title?: string
  title_ar?: string
  content?: string
  content_ar?: string
  level?: number
  media_id?: number | null
  media_url?: string
  media_alt?: string
  alt_text?: string
  alt_text_ar?: string
  caption?: string
  caption_ar?: string
  label?: string
  label_ar?: string
  url?: string
  items?: Array<{ title?: string; title_ar?: string; description?: string; description_ar?: string }>
}

const textFor = (block: CustomPageBlock, key: 'title' | 'content' | 'caption' | 'label' | 'alt_text', language: Language) => {
  const record = block as Record<string, unknown>
  const preferred = language === 'ar' ? record[`${key}_ar`] : record[key]
  const fallback = record[key]
  return typeof preferred === 'string' && preferred.trim() ? preferred : typeof fallback === 'string' ? fallback : ''
}

export function PageBlocks({ blocks, language }: { blocks: CustomPageBlock[]; language: Language }) {
  const ar = language === 'ar'
  if (!blocks.length) return <div className="page-blocks-empty">{ar ? 'لا يوجد محتوى منشور في هذه الصفحة بعد.' : 'This page does not have published content yet.'}</div>
  return <div className="custom-page-blocks" dir={ar ? 'rtl' : 'ltr'}>
    {blocks.map((block, index) => {
      const key = block.id || `${block.type}-${index}`
      if (block.type === 'heading') {
        const level = Math.min(3, Math.max(2, Number(block.level) || 2))
        const heading = textFor(block, 'title', language)
        return level === 3 ? <h3 className="custom-block-heading" key={key}>{heading}</h3> : <h2 className="custom-block-heading" key={key}>{heading}</h2>
      }
      if (block.type === 'text') {
        const content = textFor(block, 'content', language)
        return <div className="custom-block-richtext markdown-body" key={key}><ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}>{content}</ReactMarkdown></div>
      }
      if (block.type === 'callout') {
        const content = textFor(block, 'content', language)
        return content ? <aside className="custom-block-callout" key={key}><p>{content}</p></aside> : null
      }
      if (block.type === 'image') {
        return block.media_url ? <figure className="custom-block-image" key={key}><img src={block.media_url} alt={textFor(block, 'alt_text', language) || block.media_alt || ''} loading="lazy" /><figcaption>{textFor(block, 'caption', language)}</figcaption></figure> : null
      }
      if (block.type === 'button') {
        const label = textFor(block, 'label', language)
        if (!block.url || !label) return null
        const external = /^https?:\/\//i.test(block.url)
        return <div className="custom-block-button" key={key}><a className="button button-primary" href={safeHref(block.url)} target={external ? '_blank' : undefined} rel={external ? 'noreferrer' : undefined}>{label}<ArrowUpRight size={16} /></a></div>
      }
      if (block.type === 'features') {
        const items = block.items || []
        return <div className="custom-block-features" key={key}>{items.map((item, itemIndex) => {
          const title = ar ? item.title_ar || item.title : item.title || item.title_ar
          const description = ar ? item.description_ar || item.description : item.description || item.description_ar
          return <article key={`${key}-${itemIndex}`}><h3>{title}</h3>{description && <p>{description}</p>}</article>
        })}</div>
      }
      return null
    })}
  </div>
}
