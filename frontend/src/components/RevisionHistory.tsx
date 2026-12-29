import { useRef, useState } from 'react'
import { useModalFocus } from './useModalFocus'
import { History, RotateCcw, X } from 'lucide-react'
import { api } from '../api/client'
import type { ContentRecordResponse, RevisionPageResponse, RevisionRecord } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'

type Revision = RevisionRecord

export default function RevisionHistory({ entityType, entityId, title, onClose, onRestored }: {
  entityType: string
  entityId: number
  title: string
  onClose: () => void
  onRestored: () => void
}) {
  const modalRef = useRef<HTMLDivElement>(null)
  useModalFocus(modalRef, true, onClose)
  const [page, setPage] = useState(1)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const pageSize = 10
  const revisionsQuery = useApiQuery<RevisionPageResponse>(queryKeys.revisions(entityType, entityId, page), '/admin/revisions', { params: { entity_type: entityType, entity_id: entityId, page, page_size: pageSize }, staleTime: 10_000, placeholderData: previous => previous })
  const items = revisionsQuery.data?.items || []
  const total = revisionsQuery.data?.total || 0
  const loading = revisionsQuery.isPending
  const load = () => revisionsQuery.refetch()
  const restore = async (revision: Revision) => {
    if (!window.confirm(`Restore revision #${revision.id} (${revision.action})? The current version is kept in history.`)) return
    setError(''); setNotice('')
    try {
      await api.post<ContentRecordResponse>(`/admin/revisions/${revision.id}/restore`)
      setNotice(`Revision #${revision.id} restored.`)
      onRestored(); await load()
    } catch (err) { setError(err instanceof Error ? err.message : 'Unable to restore revision') }
  }
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  return <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
    <div ref={modalRef} className="message-modal" role="dialog" aria-modal="true" aria-label={`Revision history for ${title}`} tabIndex={-1}>
      <div className="message-modal-head"><div><span className="eyebrow"><History size={13} /> REVISION HISTORY</span><h2>{title}</h2></div>
        <button className="icon-button" aria-label="Close revision history" onClick={onClose}><X size={19} /></button></div>
      {(error || revisionsQuery.error?.message) && <div className="alert alert-error">{error || revisionsQuery.error?.message}</div>}
      {notice && <div className="alert alert-success">{notice}</div>}
      {loading ? <div className="table-loading"><span className="spinner" /> Loading revisions…</div>
        : items.length ? <div className="message-list">{items.map(revision => <div className="message-row" key={revision.id}>
            <span className="message-main"><span className="message-line"><strong>#{revision.id} · {revision.action}</strong>
              <time>{revision.created_at ? new Date(revision.created_at).toLocaleString() : ''}</time></span></span>
            <button type="button" className="button button-secondary" onClick={() => void restore(revision)}>
              <RotateCcw size={14} /> Restore</button>
          </div>)}</div>
        : <div className="empty-state"><strong>No revisions yet</strong><span>Changes to this item will appear here.</span></div>}
      <div className="table-pagination"><span>{total} revision{total === 1 ? '' : 's'}</span>
        <div><button disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</button>
          <span>Page {page} of {pageCount}</span>
          <button disabled={page >= pageCount} onClick={() => setPage(p => p + 1)}>Next</button></div></div>
    </div>
  </div>
}
