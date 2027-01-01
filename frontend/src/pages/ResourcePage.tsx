import { useEffect, useMemo, useState } from 'react'
import { ArrowDownUp, Check, Edit3, History, Plus, RotateCcw, Search, Trash2 } from 'lucide-react'
import { api, type ContentItem } from '../api/client'
import type { AdminPageResponse, ContentRecordResponse, MessageResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'
import ContentEditor from '../components/ContentEditor'
import ConfirmDialog from '../components/ConfirmDialog'
import RevisionHistory from '../components/RevisionHistory'
import { resourceDefinitions } from './resourceConfig'

export default function ResourcePage({ resource }: { resource: string }) {
  const config = resourceDefinitions[resource]
  const endpoint = config?.endpoint || resource
  const configFields = config?.fields ?? []
  const singular = config?.singular || resource
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [category, setCategory] = useState('')
  const [actionError, setError] = useState('')
  const [editorOpen, setEditorOpen] = useState(false)
  const [editing, setEditing] = useState<ContentItem | undefined>()
  const [saving, setSaving] = useState(false)
  const [page, setPage] = useState(1)
  const [deleted, setDeleted] = useState(false)
  const [historyItem, setHistoryItem] = useState<ContentItem | undefined>()
  const [pendingDelete, setPendingDelete] = useState<ContentItem | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [notice, setNotice] = useState('')
  const pageSize = 20
  const [debouncedSearch, setDebouncedSearch] = useState('')
  useEffect(() => { const timer = setTimeout(() => setDebouncedSearch(search), search ? 300 : 0); return () => clearTimeout(timer) }, [search])
  useEffect(() => { setNotice(''); setError('') }, [resource])
  useEffect(() => { if (!notice) return; const timer = setTimeout(() => setNotice(''), 6000); return () => clearTimeout(timer) }, [notice])
  const params = { page, page_size: pageSize, search: debouncedSearch || undefined, status: status && ['projects', 'research', 'articles'].includes(resource) ? status : undefined, category: category || undefined, deleted: deleted || undefined }
  const resourceQuery = useApiQuery<AdminPageResponse>(queryKeys.admin(endpoint, params), `/admin/${endpoint}`, { params, staleTime: 15_000, placeholderData: previous => previous })
  const items = (resourceQuery.data?.items || []) as ContentItem[]
  const total = resourceQuery.data?.total || 0
  const loading = resourceQuery.isPending
  const error = actionError || resourceQuery.error?.message || ''
  const load = () => resourceQuery.refetch()
  const openCreate = () => { setEditing(undefined); setEditorOpen(true) }
  const openEdit = (item: ContentItem) => { setEditing(item); setEditorOpen(true) }
  const save = async (payload: Record<string, unknown>) => {
    setSaving(true)
    try { if (editing) await api.put<ContentRecordResponse>(`/admin/${endpoint}/${editing.id}`, payload); else await api.post<ContentRecordResponse>(`/admin/${endpoint}`, payload); setEditorOpen(false); await load() }
    finally { setSaving(false) }
  }
  const remove = async () => {
    if (!pendingDelete) return
    setDeleting(true); setError(''); setNotice('')
    try {
      await api.delete<MessageResponse>(`/admin/${endpoint}/${pendingDelete.id}`)
      setPendingDelete(null); setNotice('Moved to Deleted. You can restore it from the Deleted filter.')
      if (items.length === 1 && page > 1) setPage(page - 1); else await load()
    } catch (err) { setError(err instanceof Error ? err.message : 'Unable to delete item') }
    finally { setDeleting(false) }
  }
  const restore = async (item: ContentItem) => {
    setError(''); setNotice('')
    try { await api.post<ContentRecordResponse>(`/admin/${endpoint}/${item.id}/restore`); setNotice('Restored.'); await load() }
    catch (err) { setError(err instanceof Error ? err.message : 'Unable to restore item') }
  }
  const entityType = ({ projects: 'project', research: 'research', articles: 'article', skills: 'skill', experiences: 'experience', education: 'education', certifications: 'certification' } as Record<string, string>)[endpoint] || singular
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const categories = useMemo(() => {
    const configured = configFields.find(field => field.name === 'category')?.options
    return configured?.length ? configured : Array.from(new Set(items.map(item => item.category).filter((value): value is string => typeof value === 'string' && value.length > 0)))
  }, [configFields, items])
  const emptyFields = useMemo(() => configFields, [configFields])
  if (!config) return <div className="alert alert-error">Unknown content type.</div>
  return <div className="page-stack">
    <div className="page-heading"><div><span className="eyebrow">CONTENT MANAGEMENT</span><h1>{config.title}</h1><p>{config.description}</p></div><button className="button button-primary" onClick={openCreate}><Plus size={17} /> Add {config.singular}</button></div>
    <section className="panel content-panel">
      <div className="content-toolbar"><div className="search-field"><Search size={16} /><input aria-label={`Search ${config.title}`} value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} placeholder={`Search ${config.title.toLowerCase()}…`} /></div><div className="toolbar-right">{config.fields.some(field => field.name === 'category') && <select aria-label="Filter by category" value={category} onChange={e => { setCategory(e.target.value); setPage(1) }}><option value="">All categories</option>{categories.map(value => <option value={value} key={value}>{value}</option>)}</select>}{['projects', 'research', 'articles'].includes(resource) && <select aria-label="Filter by status" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}><option value="">All statuses</option><option value="published">Published</option><option value="draft">Draft</option><option value="archived">Archived</option></select>}<button type="button" className={deleted ? 'button button-secondary' : 'button button-quiet'} aria-pressed={deleted} onClick={() => { setDeleted(value => !value); setPage(1) }}>Deleted</button><span className="result-count">{total} {total === 1 ? 'entry' : 'entries'}{(search || status || category) ? ' (filtered)' : ''}</span></div></div>
      {error && <div className="alert alert-error table-alert">{error}</div>}{notice && <div className="alert alert-success table-alert" role="status">{notice}</div>}
      {loading ? <div className="table-loading"><span className="spinner" /> Loading content…</div> : items.length === 0 ? <div className="empty-state"><div className="empty-icon"><ArrowDownUp size={20} /></div><strong>No {config.title.toLowerCase()} found</strong><span>{search || status || category ? 'Try changing your filters.' : `Start by adding your first ${config.singular}.`}</span>{!search && !status && !category && <button className="button button-secondary" onClick={openCreate}><Plus size={15} /> Add {config.singular}</button>}</div> : <>
        <div className="table-scroll"><table className="data-table"><thead><tr>{config.columns.map(column => <th key={column.key}>{column.label}</th>)}<th className="actions-heading">Actions</th></tr></thead><tbody>{items.map(item => <tr key={item.id}>{config.columns.map(column => {
          const value = item[column.key]
          const isPrimary = ['title', 'name', 'role', 'institution'].includes(column.key)
          return <td key={column.key}>
            {column.key === 'status' && typeof value === 'string' ? <span className={`status-pill ${value}`}>{value}</span>
              : typeof value === 'boolean' ? value ? <span className="boolean-yes"><Check size={13} /> Yes</span> : <span className="muted-cell">No</span>
              : column.key === 'proficiency' && typeof value === 'number' ? `${value}%`
              : (column.key === 'published_at' || column.key === 'publication_date') && typeof value === 'string' && value ? new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: value.includes('T') ? 'short' : undefined })
              : <span className={isPrimary ? 'table-primary-text' : ''}>{typeof value === 'string' || typeof value === 'number' ? value : '—'}</span>}
          </td>
        })}<td><div className="row-actions">{deleted
              ? <button type="button" title="Restore" aria-label="Restore" onClick={() => void restore(item)}><RotateCcw size={15} /></button>
              : <><button type="button" title="Edit" aria-label="Edit" onClick={() => openEdit(item)}><Edit3 size={15} /></button><button type="button" title="Delete" aria-label="Delete" className="danger-action" onClick={() => { setError(''); setPendingDelete(item) }}><Trash2 size={15} /></button></>}
              <button type="button" title="Revision history" aria-label="Revision history" onClick={() => setHistoryItem(item)}><History size={15} /></button></div></td></tr>)}</tbody></table></div>
        <div className="table-pagination"><span>Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}</span><div><button disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</button><span>Page {page} of {pageCount}</span><button disabled={page >= pageCount} onClick={() => setPage(p => p + 1)}>Next</button></div></div>
      </>}
    </section>
    {historyItem && <RevisionHistory entityType={entityType} entityId={historyItem.id} title={String(historyItem.title || historyItem.name || historyItem.role || singular)} onClose={() => setHistoryItem(undefined)} onRestored={() => void load()} />}
    <ConfirmDialog open={pendingDelete !== null} title="Delete item" message={pendingDelete ? `Delete “${pendingDelete.title || pendingDelete.name || pendingDelete.role || singular}”? It moves to Deleted, where you can restore it.` : ''} busy={deleting} error={pendingDelete ? error : ''} onCancel={() => setPendingDelete(null)} onConfirm={() => void remove()} />
    {editorOpen && <ContentEditor title={`${editing ? 'Edit' : 'Add'} ${config.singular}`} fields={emptyFields} initial={editing} onClose={() => setEditorOpen(false)} onSave={save} saving={saving} />}
  </div>
}
