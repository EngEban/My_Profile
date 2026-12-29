import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeHighlight from 'rehype-highlight'
import { safeHref } from '../api/client'

/**
 * Shared Markdown renderer for CMS content.
 * - External links open in a new tab with rel="noopener noreferrer";
 *   unsafe schemes are neutralised by safeHref.
 * - Images lazy-load; tables scroll horizontally instead of overflowing.
 * - A content H1 is demoted to H2 so it never duplicates the page H1
 *   (other heading levels are left as authored).
 */
export default function Markdown({ children }: { children: string }) {
  return <ReactMarkdown
    remarkPlugins={[remarkGfm]}
    rehypePlugins={[rehypeHighlight]}
    components={{
      a: ({ href, children: linkChildren, title }) => {
        const safe = safeHref(href)
        const external = /^https?:\/\//i.test(safe)
        return <a href={safe} title={title} {...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>{linkChildren}</a>
      },
      img: ({ src, alt, title }) => <img src={typeof src === 'string' ? src : undefined} alt={alt || ''} title={title} loading="lazy" decoding="async" />,
      table: ({ children: tableChildren }) => <div className="markdown-table-wrap"><table>{tableChildren}</table></div>,
      h1: ({ children: headingChildren }) => <h2>{headingChildren}</h2>,
    }}
  >{children}</ReactMarkdown>
}
