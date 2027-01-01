import { ChangeEvent, useEffect, useState } from 'react'
import { FileImage, FileText, ImagePlus, Search, Trash2, UploadCloud } from 'lucide-react'
import { api, mediaUrl } from '../api/client'
import type { MediaPageResponse, MediaRecordResponse, MessageResponse } from '../api/generated'
import { queryClient, queryKeys, useApiQuery } from '../api/query'
import ConfirmDialog from '../components/ConfirmDialog'

type MediaItem = MediaRecordResponse
export default function MediaPage() {
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [actionError, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [search, setSearch] = useState('')
  const [altDrafts, setAltDrafts] = useState<Record<number, string>>({})
  const [savingAlt, setSavingAlt] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const [pendingDelete, setPendingDelete] = useState<MediaItem | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [debouncedSearch, setDebouncedSearch] = useState('')
  useEffect(() => { const timer = setTimeout(() => setDebouncedSearch(search.trim()), search ? 300 : 0); return () => clearTimeout(timer) }, [search])
  const pageSize = 60
  const mediaParams = { page, page_size: pageSize, search: debouncedSearch || undefined }
  const mediaQuery = useApiQuery<MediaPageResponse>(queryKeys.admin('media', mediaParams), '/admin/media', { params: mediaParams, staleTime: 15_000, placeholderData: previous => previous })
  const items = mediaQuery.data?.items || []
  const total = mediaQuery.data?.total ?? items.length
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const loading = mediaQuery.isPending
  const load = () => mediaQuery.refetch()
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []); if (!files.length) return
    setUploading(true); setUploadProgress(0); setError(''); setSuccess('')
    // Pre-upload checks mirror the server (12 MB, JPG/PNG/WEBP/GIF/PDF) so
    // bad files fail instantly with their name, not after a long upload.
    const allowed = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/gif', 'application/pdf', 'video/mp4', 'video/webm'])
    const failures: string[] = []
    const accepted = files.filter(file => {
      if (!allowed.has(file.type)) { failures.push(`${file.name}: unsupported type (${file.type || 'unknown'})`); return false }
      const limitMb = file.type.startsWith('video/') ? 100 : 12
      if (file.size > limitMb * 1024 * 1024) { failures.push(`${file.name}: larger than ${limitMb} MB`); return false }
      if (file.size === 0) { failures.push(`${file.name}: file is empty`); return false }
      return true
    })
    let uploaded = 0
    try {
      let completedBytes = 0
      const totalBytes = accepted.reduce((sum, file) => sum + file.size, 0) || 1
      for (const file of accepted) {
        try {
          const form = new FormData(); form.append('file', file)
          await api.post<MediaRecordResponse>('/admin/media/upload', form, {
            headers: { 'Content-Type': 'multipart/form-data' },
            timeout: 120000,
            onUploadProgress: event => {
              const loaded = completedBytes + (event.total ? Math.min(event.loaded, file.size) : 0)
              setUploadProgress(Math.min(100, Math.round((loaded / totalBytes) * 100)))
            },
          })
          uploaded += 1
        } catch (err) {
          failures.push(`${file.name}: ${err instanceof Error ? err.message : 'upload failed'}`)
        }
        completedBytes += file.size
        setUploadProgress(Math.min(100, Math.round((completedBytes / totalBytes) * 100)))
      }
      if (uploaded) setSuccess(`${uploaded} file${uploaded > 1 ? 's' : ''} uploaded successfully.`)
      if (failures.length) setError(`${failures.length} file${failures.length > 1 ? 's' : ''} failed — ${failures.join(' · ')}`)
      if (uploaded) load()
    } finally { setUploading(false); setUploadProgress(null); event.target.value = '' }
  }
  const saveAlt = async (item: MediaItem) => {
    setSavingAlt(item.id); setError(''); setSuccess('')
    try {
      const alt_text = altDrafts[item.id] ?? item.alt_text ?? ''
      const { data } = await api.patch<MediaRecordResponse>(`/admin/media/${item.id}`, { alt_text })
      // Reflect the saved alt text in every cached media list right away.
      queryClient.setQueriesData<MediaPageResponse>({ queryKey: ['api', 'admin', 'media'] }, current =>
        current ? { ...current, items: current.items.map(entry => entry.id === item.id ? { ...entry, alt_text: data.alt_text ?? alt_text } : entry) } : current)
      setAltDrafts(current => { const next = { ...current }; delete next[item.id]; return next })
      setSuccess('Alternative text saved.')
    }
    catch (err) { setError(err instanceof Error ? err.message : 'Unable to save alternative text') }
    finally { setSavingAlt(null) }
  }
  const remove = async () => {
    if (!pendingDelete) return
    setDeleting(true); setError(''); setSuccess('')
    try { await api.delete<MessageResponse>(`/admin/media/${pendingDelete.id}`); setPendingDelete(null); setSuccess('Media file deleted.'); load() } catch (err) { setError(err instanceof Error ? err.message : 'Delete failed') }
    finally { setDeleting(false) }
  }
  const filtered = items
  const formatBytes = (bytes: number) => bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(0)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return <div className="page-stack"><div className="page-heading"><div><span className="eyebrow">ASSET MANAGEMENT</span><h1>Media library</h1><p>Upload and reuse images, PDF documents and MP4/WebM videos (up to 100 MB) across your projects, research and articles.</p></div><label className={`button button-primary upload-button ${uploading ? 'disabled' : ''}`}><UploadCloud size={17} /> {uploading ? 'Uploading…' : 'Upload files'}<input type="file" multiple accept="image/jpeg,image/png,image/webp,image/gif,application/pdf,video/mp4,video/webm" onChange={upload} disabled={uploading} /></label></div>
    <div className="upload-guidance"><div className="upload-guidance-icon"><ImagePlus size={20} /></div><div><strong>One library. Many uses.</strong><span>Files can be selected from content editors and reused without uploading them again.</span></div><div className="upload-rules">JPG · PNG · WEBP · GIF · PDF <span>Max 12 MB each</span></div></div>
    {uploading && uploadProgress !== null && <div className="alert" role="status">Uploading… {uploadProgress}%<div className="completion-progress"><span style={{ width: `${uploadProgress}%` }} /></div></div>}
    {(actionError || mediaQuery.error?.message) && <div className="alert alert-error">{actionError || mediaQuery.error?.message}</div>}{success && <div className="alert alert-success">{success}</div>}
    <section className="panel media-panel"><div className="content-toolbar"><div><strong className="media-count">{total} assets</strong><span className="muted-cell"> in your library</span></div><div className="search-field"><Search size={16} /><input aria-label="Search files" value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} placeholder="Search files…" /></div></div>
      {loading && !items.length ? <div className="table-loading"><span className="spinner" /> Loading media…</div> : filtered.length ? <div className="media-grid">{filtered.map(item => <article className="media-card" key={item.id}><div className="media-preview">{item.mime_type.startsWith('image/') ? <img src={mediaUrl(item.url)} alt={item.alt_text || item.filename} loading="lazy" decoding="async" /> : item.mime_type.startsWith('video/') ? <video src={mediaUrl(item.url)} preload="metadata" muted playsInline style={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : <div className="pdf-preview"><FileText size={30} /><span>PDF</span></div>}<button className="media-delete" onClick={() => { setError(''); setPendingDelete(item) }} title="Delete asset" aria-label={`Delete ${item.filename}`}><Trash2 size={15} /></button></div><div className="media-info"><strong title={item.filename}>{item.filename}</strong><div><span>{formatBytes(item.size_bytes)}</span><span>#{item.id}</span></div>{item.mime_type.startsWith('image/') && <div className="media-alt-editor"><label htmlFor={`media-alt-${item.id}`}>Alternative text</label><input id={`media-alt-${item.id}`} value={altDrafts[item.id] ?? item.alt_text ?? ''} onChange={event => setAltDrafts(current => ({ ...current, [item.id]: event.target.value }))} placeholder="Describe the image for accessibility" maxLength={255} /><button type="button" className="button button-secondary" onClick={() => void saveAlt(item)} disabled={savingAlt === item.id}>{savingAlt === item.id ? 'Saving…' : 'Save alt text'}</button></div>}</div></article>)}</div> : <div className="empty-state"><div className="empty-icon"><FileImage size={20} /></div><strong>{search ? 'No matching files' : 'Your media library is empty'}</strong><span>{search ? 'Try another filename.' : 'Upload an image or PDF to get started.'}</span><label className="button button-secondary upload-button">Choose files<input type="file" multiple onChange={upload} /></label></div>}
          <div className="table-pagination"><span>Showing {total ? (page - 1) * pageSize + 1 : 0}–{Math.min(page * pageSize, total)} of {total}</span><div><button disabled={page <= 1} onClick={() => setPage(value => value - 1)}>Previous</button><span>Page {page} of {pageCount}</span><button disabled={page >= pageCount} onClick={() => setPage(value => value + 1)}>Next</button></div></div>
    </section><ConfirmDialog open={pendingDelete !== null} title="Delete media" message={pendingDelete ? `Delete ${pendingDelete.filename} permanently? Media files are not soft-deleted. If the file is used by any content, deletion will be blocked.` : ''} busy={deleting} error={pendingDelete ? actionError : ''} onCancel={() => setPendingDelete(null)} onConfirm={() => void remove()} /></div>
}
