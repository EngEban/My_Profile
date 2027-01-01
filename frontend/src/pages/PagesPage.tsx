import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowDown, ArrowUp, Eye, FilePlus2, Globe, History, Pencil, Plus, RotateCcw, Save, Search, Trash2, X } from 'lucide-react'
import { api, fieldErrorsFromError, type FieldErrors } from '../api/client'
import type { AdminPageResponse, ContentRecordResponse, CustomPageInput, DashboardResponse, MediaPageResponse, MediaRecordResponse, MessageResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'
import RevisionHistory from '../components/RevisionHistory'
import ConfirmDialog from '../components/ConfirmDialog'
import { useModalFocus } from '../components/useModalFocus'
import { PageBlocks, type CustomPageBlock } from './PageBlocks'

type PageRecord = {
  id: number; slug: string; title: string; title_ar?: string; excerpt?: string; excerpt_ar?: string
  blocks: CustomPageBlock[]; status: 'draft' | 'published' | 'archived'; show_in_navigation: boolean
  navigation_label?: string; navigation_label_ar?: string; navigation_order: number
  seo_title?: string; seo_description?: string; social_image_media_id?: number | null; updated_at?: string
}
type MediaItem = MediaRecordResponse
type DraftForm = Omit<PageRecord, 'id'>
const emptyForm: DraftForm = {
  slug: '', title: '', title_ar: '', excerpt: '', excerpt_ar: '', blocks: [], status: 'draft',
  show_in_navigation: false, navigation_label: '', navigation_label_ar: '', navigation_order: 100,
  seo_title: '', seo_description: '', social_image_media_id: null,
}
const blockTypes: Array<{ value: CustomPageBlock['type']; label: string }> = [
  { value: 'heading', label: 'Section heading' }, { value: 'text', label: 'Rich text / Markdown' },
  { value: 'image', label: 'Image' }, { value: 'callout', label: 'Callout' },
  { value: 'features', label: 'Feature cards' }, { value: 'button', label: 'Call-to-action button' },
]
const createId = () => `block-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

function BlockEditor({ block, media, onChange, onRemove, onMoveUp, onMoveDown, isFirst, isLast }: {
  block: CustomPageBlock; media: MediaItem[]; onChange: (next: CustomPageBlock) => void; onRemove: () => void
  onMoveUp: () => void; onMoveDown: () => void; isFirst: boolean; isLast: boolean
}) {
  const update = (patch: Partial<CustomPageBlock>) => onChange({ ...block, ...patch })
  const input = (key: keyof CustomPageBlock, label: string, value?: string, multiline = false) => {
    const arabic = String(key).endsWith('_ar')
    return <label className="page-builder-field"><span>{label}</span>{multiline
      ? <textarea rows={4} dir={arabic ? 'rtl' : undefined} lang={arabic ? 'ar' : undefined} value={String(value ?? '')} onChange={event => update({ [key]: event.target.value })} />
      : <input dir={arabic ? 'rtl' : undefined} lang={arabic ? 'ar' : undefined} value={String(value ?? '')} onChange={event => update({ [key]: event.target.value })} />}</label>
  }
  return <section className="page-builder-block">
    <header><strong>{blockTypes.find(item => item.value === block.type)?.label || block.type}</strong><div className="page-block-actions"><button type="button" onClick={onMoveUp} disabled={isFirst} aria-label="Move block up"><ArrowUp size={15} /></button><button type="button" onClick={onMoveDown} disabled={isLast} aria-label="Move block down"><ArrowDown size={15} /></button><button type="button" onClick={onRemove} aria-label="Remove block"><Trash2 size={15} /></button></div></header>
    <div className="page-builder-block-fields">
      {block.type === 'heading' && <>{input('title', 'Heading (English)', block.title)}{input('title_ar', 'العنوان (عربي)', block.title_ar)}<label className="page-builder-field"><span>Heading level</span><select value={block.level || 2} onChange={event => update({ level: Number(event.target.value) })}><option value={2}>Section heading (H2)</option><option value={3}>Subheading (H3)</option></select></label></>}
      {block.type === 'text' && <>{input('content', 'Markdown content (English)', block.content, true)}{input('content_ar', 'المحتوى (عربي)', block.content_ar, true)}</>}
      {block.type === 'callout' && <>{input('content', 'Callout text (English)', block.content, true)}{input('content_ar', 'نص الملاحظة (عربي)', block.content_ar, true)}</>}
      {block.type === 'image' && <><label className="page-builder-field"><span>Choose image from Media Library</span><select value={block.media_id || ''} onChange={event => update({ media_id: event.target.value ? Number(event.target.value) : null, media_url: media.find(item => item.id === Number(event.target.value))?.url || '', media_alt: media.find(item => item.id === Number(event.target.value))?.alt_text || '' })}><option value="">Select an uploaded image</option>{media.filter(item => item.mime_type.startsWith('image/')).map(item => <option value={item.id} key={item.id}>{item.filename} (#{item.id})</option>)}</select></label>{input('alt_text', 'Alt text (English)', block.alt_text)}{input('alt_text_ar', 'النص البديل (عربي)', block.alt_text_ar)}{input('caption', 'Caption (English)', block.caption)}{input('caption_ar', 'وصف الصورة (عربي)', block.caption_ar)}</>}
      {block.type === 'button' && <>{input('label', 'Button label (English)', block.label)}{input('label_ar', 'نص الزر (عربي)', block.label_ar)}{input('url', 'Destination URL', block.url)}</>}
      {block.type === 'features' && <>{input('content', 'Feature titles (one per line)', block.content, true)}{input('content_ar', 'عناوين المميزات (كل عنصر في سطر)', block.content_ar, true)}<p className="page-builder-hint">Each line becomes a feature card. Add detailed text in a separate text block.</p></>}
    </div>
  </section>
}

type FeatureItem = NonNullable<CustomPageBlock['items']>[number]

/**
 * The features editor only edits titles (one per line, EN + AR), but stored
 * items may also carry description/description_ar (e.g. seeded via the API).
 * Rebuilding items from titles alone used to wipe those descriptions on every
 * save. Match each edited title line back to its previous item — by English
 * title, then position when the count is unchanged (a rename), then Arabic
 * title — and carry the previous item's other fields over.
 * EN/AR lines are aligned by position: a blank line on one side no longer
 * shifts the other side's titles onto the wrong cards.
 */
function normalizeBlocks(blocks: CustomPageBlock[]): CustomPageBlock[] {
  return blocks.map(block => {
    if (block.type !== 'features') return block
    const en = (block.content || '').split('\n').map(value => value.trim())
    const ar = (block.content_ar || '').split('\n').map(value => value.trim())
    const rows = Array.from({ length: Math.max(en.length, ar.length) }, (_, index) => ({
      title: en[index] || '', title_ar: ar[index] || '',
    })).filter(row => row.title || row.title_ar)
    const previous = block.items || []
    const used = new Set<number>()
    const claim = (predicate: (item: FeatureItem) => boolean) => {
      const index = previous.findIndex((item, itemIndex) => !used.has(itemIndex) && predicate(item))
      if (index >= 0) used.add(index)
      return index >= 0 ? previous[index] : undefined
    }
    const items = rows.map((row, index) => {
      const match = (row.title ? claim(item => (item.title || '').trim() === row.title) : undefined)
        ?? (rows.length === previous.length && !used.has(index) ? (used.add(index), previous[index]) : undefined)
        ?? (row.title_ar ? claim(item => (item.title_ar || '').trim() === row.title_ar) : undefined)
      return { ...match, title: row.title, title_ar: row.title_ar }
    })
    return { ...block, items }
  })
}

/**
 * Blocks stored with items but no title lines (seeded via the API) would show
 * an empty editor and lose their items on save; derive the editable lines
 * from the items when a side is blank.
 */
function hydrateBlocks(blocks: CustomPageBlock[]): CustomPageBlock[] {
  return blocks.map(block => {
    if (block.type !== 'features' || !block.items?.length) return block
    return {
      ...block,
      content: block.content?.trim() ? block.content : block.items.map(item => item.title || '').join('\n'),
      content_ar: block.content_ar?.trim() ? block.content_ar : block.items.map(item => item.title_ar || '').join('\n'),
    }
  })
}

export default function PagesPage() {
  // Explicit preview language: the admin has no SiteContext provider, so
  // useSite() here always returned the English default.
  const [language, setLanguage] = useState<'en' | 'ar'>('en')
  const builderRef = useRef<HTMLDivElement>(null)
  const previewRef = useRef<HTMLDivElement>(null)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editorOpen, setEditorOpen] = useState(false)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [editing, setEditing] = useState<PageRecord | null>(null)
  const [form, setForm] = useState<DraftForm>(emptyForm)
  const [deleted, setDeleted] = useState(false)
  const [page, setPage] = useState(1)
  const [historyItem, setHistoryItem] = useState<PageRecord | null>(null)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const pageSize = 20

  const [debouncedSearch, setDebouncedSearch] = useState('')
  useEffect(() => { const timer = window.setTimeout(() => setDebouncedSearch(search), 220); return () => window.clearTimeout(timer) }, [search])
  const pageParams = { search: debouncedSearch || undefined, status: status || undefined, deleted: deleted || undefined, page, page_size: pageSize }
  const pagesQuery = useApiQuery<AdminPageResponse>(queryKeys.admin('pages', pageParams), '/admin/pages', { params: pageParams, staleTime: 15_000, placeholderData: previous => previous })
  const mediaQuery = useApiQuery<MediaPageResponse>(queryKeys.admin('media', { page: 1, page_size: 200 }), '/admin/media', { params: { page: 1, page_size: 200 }, staleTime: 15_000 })
  // Global counters come from the dashboard totals: the list response total
  // is filtered by search/status/deleted, and items only holds this page.
  const dashboardQuery = useApiQuery<DashboardResponse>(queryKeys.dashboard, '/admin/dashboard', { staleTime: 15_000 })
  const counts = dashboardQuery.data?.counts
  const items = (pagesQuery.data?.items || []) as unknown as PageRecord[]
  const total = pagesQuery.data?.total || 0
  const media = mediaQuery.data?.items || []
  const loading = pagesQuery.isPending
  const mediaWarning = mediaQuery.isError ? 'Pages loaded, but the Media Library could not be loaded. Image blocks will be unavailable until it reconnects.' : ''
  const load = () => Promise.all([pagesQuery.refetch(), mediaQuery.refetch()])
  const openCreate = () => { setEditing(null); setForm({ ...emptyForm, blocks: [] }); setEditorOpen(true); setNotice('') }
  const openEdit = (item: PageRecord) => {
    setEditing(item)
    setForm({ ...emptyForm, ...item, blocks: hydrateBlocks((item.blocks || []).map(block => ({ ...block }))) })
    setEditorOpen(true); setNotice('')
  }
  const updateForm = <K extends keyof DraftForm>(key: K, value: DraftForm[K]) => setForm(current => ({ ...current, [key]: value }))
  const addBlock = (type: CustomPageBlock['type']) => {
    const next: CustomPageBlock = { id: createId(), type }
    if (type === 'heading') next.level = 2
    if (type === 'image') next.media_id = null
    setForm(current => ({ ...current, blocks: [...current.blocks, next] }))
  }
  const updateBlock = (index: number, block: CustomPageBlock) => updateForm('blocks', form.blocks.map((item, itemIndex) => itemIndex === index ? block : item))
  const moveBlock = (index: number, offset: number) => {
    const target = index + offset
    if (target < 0 || target >= form.blocks.length) return
    const next = [...form.blocks]
    ;[next[index], next[target]] = [next[target], next[index]]
    updateForm('blocks', next)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setSaving(true); setError(''); setNotice(''); setFieldErrors({})
    try {
      const payload = { ...form, blocks: normalizeBlocks(form.blocks) } as unknown as CustomPageInput
      const response = editing
        ? await api.put<ContentRecordResponse>(`/admin/pages/${editing.id}`, payload)
        : await api.post<ContentRecordResponse>('/admin/pages', payload)
      setNotice(form.status === 'published' ? 'Page saved and published.' : 'Page saved. It is not visible to visitors until published.')
      setEditing(response.data as unknown as PageRecord)
      setForm({ ...emptyForm, ...(response.data as unknown as PageRecord), blocks: hydrateBlocks(((response.data as unknown as PageRecord).blocks || []) as CustomPageBlock[]) })
      await load()
    } catch (err) { setFieldErrors(fieldErrorsFromError(err)); setError(err instanceof Error ? err.message : 'Could not save the page.') }
    finally { setSaving(false) }
  }
  const [pendingDelete, setPendingDelete] = useState<PageRecord | null>(null)
  const [deleting, setDeleting] = useState(false)
  const remove = async () => {
    if (!pendingDelete) return
    setDeleting(true); setError('')
    try { await api.delete<MessageResponse>(`/admin/pages/${pendingDelete.id}`); setPendingDelete(null); await load(); setNotice('Page moved to Deleted. You can restore it from the Deleted filter.') }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not delete the page.') }
    finally { setDeleting(false) }
  }

  const restore = async (item: PageRecord) => {
    try { await api.post<ContentRecordResponse>(`/admin/pages/${item.id}/restore`); setNotice('Page restored.'); await load() }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not restore the page.') }
  }
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const pageTitle = 'Pages management'
  useModalFocus(builderRef, editorOpen, () => { setEditorOpen(false); setPreviewOpen(false) })
  useModalFocus(previewRef, previewOpen, () => setPreviewOpen(false))

  return <div className="page-stack pages-management">
    <div className="page-heading"><div><span className="eyebrow">CONTENT WORKSPACE / CUSTOM PAGES</span><h1>{pageTitle}</h1><p>Create custom pages without editing React code. Build sections, preview, then publish.</p></div><button className="button button-primary" onClick={openCreate}><Plus size={16} /> Create page</button></div>
    <div className="page-management-stats"><div><span>Total pages</span><strong>{counts?.pages ?? '—'}</strong></div><div><span>Published</span><strong>{counts?.published_pages ?? '—'}</strong></div><div><span>In navigation</span><strong>{counts?.navigation_pages ?? '—'}</strong></div></div>
    {notice && <div className="alert alert-success" role="status">{notice}</div>}{mediaWarning && <div className="alert alert-warning" role="status">{mediaWarning}</div>}{(error || pagesQuery.error?.message) && <div className="alert alert-error" role="alert">{error || pagesQuery.error?.message}<button className="button button-secondary" onClick={() => void load()}>Retry</button></div>}
    <section className="panel pages-table-panel"><div className="resource-toolbar"><label className="resource-search"><Search size={16} /><input value={search} onChange={event => { setSearch(event.target.value); setPage(1) }} placeholder="Search pages by title or slug…" /></label><select value={status} onChange={event => { setStatus(event.target.value); setPage(1) }}><option value="">All statuses</option><option value="draft">Draft</option><option value="published">Published</option><option value="archived">Archived</option></select><button type="button" className={deleted ? 'button button-secondary' : 'button button-quiet'} aria-pressed={deleted} onClick={() => { setDeleted(value => !value); setPage(1) }}>Deleted</button></div>
      {loading ? <div className="resource-loading">Loading pages…</div> : items.length ? <div className="resource-table-wrap"><table className="resource-table"><thead><tr><th>Page</th><th>URL</th><th>Status</th><th>Navigation</th><th>Updated</th><th>Actions</th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td><strong>{item.title}</strong><small>{item.title_ar}</small></td><td><code>/pages/{item.slug}</code></td><td><span className={`status-pill ${item.status}`}>{item.status}</span></td><td>{item.status === 'published' && item.show_in_navigation ? <span className="pages-nav-visible"><Globe size={13} /> Visible</span> : <span className="muted-text">Hidden</span>}</td><td>{item.updated_at ? new Date(item.updated_at).toLocaleDateString() : '—'}</td><td><div className="row-actions">{deleted
                ? <button onClick={() => void restore(item)} title="Restore page"><RotateCcw size={15} /></button>
                : <><button onClick={() => openEdit(item)} title="Edit page"><Pencil size={15} /></button><button onClick={() => { openEdit(item); setPreviewOpen(true) }} title="Preview page"><Eye size={15} /></button><button onClick={() => { setError(''); setPendingDelete(item) }} title="Delete page"><Trash2 size={15} /></button></>}
                <button onClick={() => setHistoryItem(item)} title="Revision history"><History size={15} /></button></div></td></tr>)}</tbody></table></div> : <div className="empty-state compact"><FilePlus2 size={28} /><strong>No custom pages yet</strong><span>Create your first page such as Services, Publications or a technical landing page.</span><button className="button button-secondary" onClick={openCreate}>Create your first page</button></div>}
    </section>

    <div className="table-pagination"><span>Showing {total ? (page - 1) * pageSize + 1 : 0}–{Math.min(page * pageSize, total)} of {total}</span><div><button disabled={page <= 1} onClick={() => setPage(value => value - 1)}>Previous</button><span>Page {page} of {pageCount}</span><button disabled={page >= pageCount} onClick={() => setPage(value => value + 1)}>Next</button></div></div>
    <ConfirmDialog open={pendingDelete !== null} title="Delete page" message={pendingDelete ? `Delete “${pendingDelete.title}”? It moves to Deleted, where you can restore it.` : ''} busy={deleting} error={pendingDelete ? error : ''} onCancel={() => setPendingDelete(null)} onConfirm={() => void remove()} />
    {historyItem && <RevisionHistory entityType="page" entityId={historyItem.id} title={historyItem.title} onClose={() => setHistoryItem(null)} onRestored={() => void load()} />}
    {editorOpen && <div className="modal-backdrop page-builder-backdrop"><div ref={builderRef} className="page-builder-modal" role="dialog" aria-modal="true" aria-label={editing ? 'Edit page' : 'Create a page'} tabIndex={-1}><header className="page-builder-header"><div><span className="eyebrow">CUSTOM PAGE BUILDER</span><h2>{editing ? 'Edit page' : 'Create a page'}</h2><p>Compose sections in order. Add Arabic and English content independently.</p></div><button className="icon-button" onClick={() => { setEditorOpen(false); setPreviewOpen(false) }} aria-label="Close"><X size={20} /></button></header>
      <form onSubmit={submit} className="page-builder-form"><div className="page-builder-main"><section className="page-builder-section"><h3>Page details</h3><div className="page-builder-grid"><label className="page-builder-field"><span>Title (English) *</span><input required value={form.title} onChange={event => updateForm('title', event.target.value)} />{fieldErrors.title && <small className="form-error" role="alert">{fieldErrors.title}</small>}</label><label className="page-builder-field"><span>العنوان (عربي)</span><input dir="rtl" lang="ar" value={form.title_ar} onChange={event => updateForm('title_ar', event.target.value)} /></label><label className="page-builder-field"><span>URL slug</span><input value={form.slug || ''} onChange={event => updateForm('slug', event.target.value)} placeholder="leave blank to create from title" />{fieldErrors.slug && <small className="form-error" role="alert">{fieldErrors.slug}</small>}</label><label className="page-builder-field"><span>Status</span><select value={form.status} onChange={event => updateForm('status', event.target.value as DraftForm['status'])}><option value="draft">Draft</option><option value="published">Published</option><option value="archived">Archived</option></select></label><label className="page-builder-field wide"><span>Short description (English)</span><textarea rows={2} value={form.excerpt || ''} onChange={event => updateForm('excerpt', event.target.value)} /></label><label className="page-builder-field wide"><span>الوصف المختصر (عربي)</span><textarea rows={2} dir="rtl" lang="ar" value={form.excerpt_ar || ''} onChange={event => updateForm('excerpt_ar', event.target.value)} /></label></div></section>
        <section className="page-builder-section"><div className="page-builder-section-heading"><div><h3>Page sections</h3><p>Use simple blocks to build the page. You can reorder them at any time.</p></div><select aria-label="Add content block" value="" onChange={event => { if (event.target.value) addBlock(event.target.value as CustomPageBlock['type']) }}><option value="">+ Add section</option>{blockTypes.map(block => <option value={block.value} key={block.value}>{block.label}</option>)}</select></div>
          {form.blocks.length ? form.blocks.map((block, index) => <BlockEditor key={block.id || index} block={block} media={media} onChange={next => updateBlock(index, next)} onRemove={() => updateForm('blocks', form.blocks.filter((_, i) => i !== index))} onMoveUp={() => moveBlock(index, -1)} onMoveDown={() => moveBlock(index, 1)} isFirst={index === 0} isLast={index === form.blocks.length - 1} />) : <div className="page-builder-empty">No sections yet. Add a heading, text, image or call-to-action to start building.</div>}
        </section>
        <section className="page-builder-section"><h3>Navigation & SEO</h3><div className="page-builder-grid"><label className="page-builder-field"><span>Navigation label (English)</span><input value={form.navigation_label || ''} onChange={event => updateForm('navigation_label', event.target.value)} /></label><label className="page-builder-field"><span>اسم الرابط في القائمة (عربي)</span><input dir="rtl" lang="ar" value={form.navigation_label_ar || ''} onChange={event => updateForm('navigation_label_ar', event.target.value)} /></label><label className="page-builder-field"><span>Navigation order</span><input type="number" lang="en" dir="ltr" inputMode="decimal" value={form.navigation_order} onChange={event => updateForm('navigation_order', Number(event.target.value))} /></label><label className="page-builder-field"><span>Social image</span><select value={form.social_image_media_id || ''} onChange={event => updateForm('social_image_media_id', event.target.value ? Number(event.target.value) : null)}><option value="">No image</option>{media.filter(item => item.mime_type.startsWith('image/')).map(item => <option key={item.id} value={item.id}>{item.filename}</option>)}</select></label><label className="page-builder-field wide"><span>SEO title</span><input value={form.seo_title || ''} onChange={event => updateForm('seo_title', event.target.value)} maxLength={255} /></label><label className="page-builder-field wide"><span>SEO description</span><textarea rows={3} value={form.seo_description || ''} onChange={event => updateForm('seo_description', event.target.value)} maxLength={500} /></label><label className="page-builder-checkbox"><input type="checkbox" checked={form.show_in_navigation} onChange={event => updateForm('show_in_navigation', event.target.checked)} /><span>Show in public navigation after publishing</span></label></div></section>
        {error && <div className="alert alert-error" role="alert">{error}</div>}{notice && <div className="alert alert-success" role="status">{notice}</div>}
      </div><aside className="page-builder-sidebar"><div className="page-builder-sidebar-card"><span className="eyebrow">PUBLISHING</span><p>Draft pages remain private. Published pages can be shared and optionally added to your website navigation.</p><button className="button button-secondary" type="button" onClick={() => setPreviewOpen(true)}><Eye size={15} /> Preview</button><button className="button button-primary" type="submit" disabled={saving}><Save size={15} /> {saving ? 'Saving…' : editing ? 'Save changes' : 'Create page'}</button><button className="button button-quiet" type="button" onClick={() => { setEditorOpen(false); setPreviewOpen(false) }}>Close editor</button></div><div className="page-builder-sidebar-card"><span className="eyebrow">PUBLIC URL</span><code>/{language}/pages/{form.slug || 'your-page-slug'}</code><small>URL is generated automatically when the slug is empty.</small></div></aside></form>
    </div></div>}
    {previewOpen && <div className="modal-backdrop page-preview-backdrop"><div ref={previewRef} className="page-preview-modal public-site identity-preview" role="dialog" aria-modal="true" aria-label="Page preview" tabIndex={-1} dir={language === 'ar' ? 'rtl' : 'ltr'}><header><div><span className="eyebrow">LIVE EDITOR PREVIEW</span><h2>{language === 'ar' ? form.title_ar || form.title : form.title}</h2></div><div className="preview-language-toggle" role="group" aria-label="Preview language"><button type="button" className={language === 'en' ? 'active' : ''} onClick={() => setLanguage('en')}>English</button><button type="button" className={language === 'ar' ? 'active' : ''} onClick={() => setLanguage('ar')}>العربية</button></div><button className="icon-button" onClick={() => setPreviewOpen(false)} aria-label="Close preview"><X size={19} /></button></header><p className="page-preview-excerpt">{language === 'ar' ? form.excerpt_ar || form.excerpt : form.excerpt}</p><PageBlocks blocks={normalizeBlocks(form.blocks)} language={language} /></div></div>}
  </div>
}
