import { useEffect, useRef, useState } from 'react'
import { useModalFocus } from '../components/useModalFocus'
import ConfirmDialog from '../components/ConfirmDialog'
import { Archive, Mail, MailOpen, RotateCcw, Search, Trash2, X } from 'lucide-react'
import { api } from '../api/client'
import type { AdminPageResponse, ContentRecordResponse, DashboardResponse, MessageResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'

type Message = ContentRecordResponse & { id: number; name: string; email: string; subject: string; message: string; status: string; created_at: string }
export default function MessagesPage() {
  const [filter, setFilter] = useState('')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Message | null>(null)
  const [page, setPage] = useState(1)
  const pageSize = 20
  const [error, setError] = useState('')
  const [pendingDelete, setPendingDelete] = useState<Message | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [debouncedSearch, setDebouncedSearch] = useState('')
  useEffect(() => { const timer = setTimeout(() => setDebouncedSearch(search), search ? 300 : 0); return () => clearTimeout(timer) }, [search])
  const params = { page, page_size: pageSize, status: filter && filter !== 'deleted' ? filter : undefined, deleted: filter === 'deleted' || undefined, search: debouncedSearch || undefined }
  const messagesQuery = useApiQuery<AdminPageResponse>(queryKeys.admin('messages', params), '/admin/messages', { params, staleTime: 15_000, placeholderData: previous => previous })
  const items = (messagesQuery.data?.items || []) as Message[]
  const total = messagesQuery.data?.total || 0
  // The list response has no unread total and items only holds this page
  // (filtered, too); the dashboard counts carry the global unread figure.
  const dashboardQuery = useApiQuery<DashboardResponse>(queryKeys.dashboard, '/admin/dashboard', { staleTime: 15_000 })
  const unreadTotal = dashboardQuery.data?.counts.unread_messages
  const loading = messagesQuery.isPending
  const load = () => messagesQuery.refetch()
  const modalRef = useRef<HTMLDivElement>(null)
  useModalFocus(modalRef, selected !== null, () => setSelected(null))
  const setStatus = async (message: Message, status: string) => { try { await api.patch<ContentRecordResponse>(`/admin/messages/${message.id}`, null, { params: { status } }); if (selected?.id === message.id) setSelected({ ...message, status }); load() } catch (err) { setError(err instanceof Error ? err.message : 'Unable to update message') } }
  const remove = async () => { if (!pendingDelete) return; setDeleting(true); setError(''); try { await api.delete<MessageResponse>(`/admin/messages/${pendingDelete.id}`); setPendingDelete(null); setSelected(null); if (items.length === 1 && page > 1) setPage(page - 1); else load() } catch (err) { setError(err instanceof Error ? err.message : 'Unable to delete message') } finally { setDeleting(false) } }
  const restore = async (message: Message) => { try { await api.post<ContentRecordResponse>(`/admin/messages/${message.id}/restore`); setSelected(null); load() } catch (err) { setError(err instanceof Error ? err.message : 'Unable to restore message') } }
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  return <div className="page-stack"><div className="page-heading"><div><span className="eyebrow">INBOX</span><h1>Contact messages</h1><p>Review enquiries received through your public contact form.</p></div><div className="inbox-total"><Mail size={17} /><strong>{unreadTotal ?? '—'}</strong><span>unread</span></div></div>
    {(error || messagesQuery.error?.message) && <div className="alert alert-error">{error || messagesQuery.error?.message}</div>}
    <section className="panel content-panel"><div className="content-toolbar"><div className="message-filters">{[['', 'All'], ['unread', 'Unread'], ['read', 'Read'], ['archived', 'Archived'], ['deleted', 'Deleted']].map(([value, label]) => <button key={value} className={filter === value ? 'active' : ''} onClick={() => { setFilter(value); setPage(1) }}>{label}</button>)}</div><div className="search-field"><Search size={16} /><input aria-label="Search messages" value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} placeholder="Search messages…" /></div></div>
      {loading ? <div className="table-loading"><span className="spinner" /> Loading inbox…</div> : items.length ? <div className="message-list">{items.map(message => <button className={`message-row ${message.status === 'unread' ? 'unread' : ''}`} key={message.id} onClick={() => { setSelected(message.status === 'unread' ? { ...message, status: 'read' } : message); if (message.status === 'unread') setStatus(message, 'read') }}><span className="message-avatar">{message.name.slice(0, 1).toUpperCase()}</span><span className="message-main"><span className="message-line"><strong>{message.name}</strong><span>{message.email}</span><time dir="ltr">{new Date(message.created_at).toLocaleDateString('en-GB')}</time></span><span className="message-subject">{message.subject || 'No subject'}</span><span className="message-excerpt">{message.message}</span></span>{message.status === 'unread' && <span className="unread-dot" />}</button>)}</div> : <div className="empty-state"><div className="empty-icon"><Mail size={20} /></div><strong>Your inbox is clear</strong><span>Contact form submissions will appear here.</span></div>}
      <div className="table-pagination"><span>Showing {total ? (page - 1) * pageSize + 1 : 0}–{Math.min(page * pageSize, total)} of {total}</span><div><button disabled={page <= 1} onClick={() => setPage(value => value - 1)}>Previous</button><span>Page {page} of {pageCount}</span><button disabled={page >= pageCount} onClick={() => setPage(value => value + 1)}>Next</button></div></div>
    </section>
    {selected && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setSelected(null) }}><div ref={modalRef} className="message-modal" role="dialog" aria-modal="true" aria-label="Message details" tabIndex={-1}><div className="message-modal-head"><div><span className="eyebrow">INCOMING MESSAGE · #{selected.id}</span><h2>{selected.subject || 'No subject'}</h2></div><button className="icon-button" aria-label="Close message" onClick={() => setSelected(null)}><X size={19} /></button></div><div className="sender-card"><span className="message-avatar large">{selected.name.slice(0, 1).toUpperCase()}</span><div><strong>{selected.name}</strong><a href={`mailto:${selected.email}`}>{selected.email}</a></div><time dir="ltr">{new Date(selected.created_at).toLocaleString('en-GB')}</time></div><div className="message-body">{selected.message}</div><div className="message-actions"><button className="button button-quiet" onClick={() => setStatus(selected, 'archived')}><Archive size={15} /> Archive</button><button className="button button-quiet" onClick={() => setStatus(selected, selected.status === 'read' ? 'unread' : 'read')}>{selected.status === 'read' ? <Mail size={15} /> : <MailOpen size={15} />} Mark {selected.status === 'read' ? 'unread' : 'read'}</button>{filter === 'deleted'
          ? <button className="button button-secondary" onClick={() => void restore(selected)}><RotateCcw size={15} /> Restore</button>
          : <button className="button button-danger" onClick={() => { setError(''); setPendingDelete(selected) }}><Trash2 size={15} /> Delete</button>}<a className="button button-primary" href={`mailto:${selected.email}?subject=${encodeURIComponent(`Re: ${selected.subject || 'Your message'}`)}`}>Reply by email</a></div></div></div>}
    <ConfirmDialog open={pendingDelete !== null} title="Delete message" message="Delete this message? It moves to Deleted, where you can restore it." busy={deleting} error={pendingDelete ? error : ''} onCancel={() => setPendingDelete(null)} onConfirm={() => void remove()} />
  </div>
}
