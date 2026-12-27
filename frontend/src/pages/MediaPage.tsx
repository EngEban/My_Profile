import { ChangeEvent, useEffect, useState } from 'react'
import { FileImage, FileText, ImagePlus, Search, Trash2, UploadCloud } from 'lucide-react'
import { api, mediaUrl, type PageResult } from '../api/client'

type MediaItem = { id: number; filename: string; url: string; mime_type: string; size_bytes: number; created_at: string; alt_text?: string | null }
export default function MediaPage() {
  const [items, setItems] = useState<MediaItem[]>([])
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [search, setSearch] = useState('')
  const [altDrafts, setAltDrafts] = useState<Record<number, string>>({})
  const [savingAlt, setSavingAlt] = useState<number | null>(null)
  const load = () => { setLoading(true); api.get<PageResult<MediaItem>>('/admin/media?page_size=200').then(({ data }) => setItems(data.items || [])).catch(err => setError(err.message)).finally(() => setLoading(false)) }
  useEffect(() => { load() }, [])
  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files || []); if (!files.length) return
    setUploading(true); setUploadProgress(0); setError(''); setSuccess('')
    try {
      let completedBytes = 0
      const totalBytes = files.reduce((sum, file) => sum + file.size, 0) || 1
      for (const file of files) {
        const form = new FormData(); form.append('file', file)
        await api.post('/admin/media/upload', form, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 120000,
          onUploadProgress: event => {
            const loaded = completedBytes + (event.total ? Math.min(event.loaded, file.size) : 0)
            setUploadProgress(Math.min(100, Math.round((loaded / totalBytes) * 100)))
          },
        })
        completedBytes += file.size
        setUploadProgress(Math.min(100, Math.round((completedBytes / totalBytes) * 100)))
      }
      setSuccess(`${files.length} file${files.length > 1 ? 's' : ''} uploaded successfully.`); load()
    } catch (err) { setError(err instanceof Error ? err.message : 'Upload failed') } finally { setUploading(false); setUploadProgress(null); event.target.value = '' }
  }
  const saveAlt = async (item: MediaItem) => {
    setSavingAlt(item.id); setError(''); setSuccess('')
    try { const alt_text = altDrafts[item.id] ?? item.alt_text ?? ''; await api.patch(`/admin/media/${item.id}`, { alt_text }); setItems(current => current.map(file => file.id === item.id ? { ...file, alt_text } : file)); setSuccess('Alternative text saved.') }
    catch (err) { setError(err instanceof Error ? err.message : 'Unable to save alternative text') }
    finally { setSavingAlt(null) }
  }
  const remove = async (item: MediaItem) => {
    if (!window.confirm(`Delete ${item.filename} permanently? Media files are not soft-deleted.`)) return
    try { await api.delete(`/admin/media/${item.id}`); setSuccess('Media file deleted.'); load() } catch (err) { setError(err instanceof Error ? err.message : 'Delete failed') }
  }
  const filtered = items.filter(item => item.filename.toLowerCase().includes(search.toLowerCase()))
  const formatBytes = (bytes: number) => bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(0)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return <div className="page-stack"><div className="page-heading"><div><span className="eyebrow">ASSET MANAGEMENT</span><h1>Media library</h1><p>Upload and reuse images or PDF documents across your projects, research and articles.</p></div><label className={`button button-primary upload-button ${uploading ? 'disabled' : ''}`}><UploadCloud size={17} /> {uploading ? 'Uploading…' : 'Upload files'}<input type="file" multiple accept="image/jpeg,image/png,image/webp,image/gif,application/pdf" onChange={upload} disabled={uploading} /></label></div>
    <div className="upload-guidance"><div className="upload-guidance-icon"><ImagePlus size={20} /></div><div><strong>One library. Many uses.</strong><span>Files can be selected from content editors and reused without uploading them again.</span></div><div className="upload-rules">JPG · PNG · WEBP · GIF · PDF <span>Max 12 MB each</span></div></div>
    {uploading && uploadProgress !== null && <div className="alert" role="status">Uploading… {uploadProgress}%<div className="completion-progress"><span style={{ width: `${uploadProgress}%` }} /></div></div>}
    {error && <div className="alert alert-error">{error}</div>}{success && <div className="alert alert-success">{success}</div>}
    <section className="panel media-panel"><div className="content-toolbar"><div><strong className="media-count">{items.length} assets</strong><span className="muted-cell"> in your library</span></div><div className="search-field"><Search size={16} /><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search files…" /></div></div>
      {loading ? <div className="table-loading"><span className="spinner" /> Loading media…</div> : filtered.length ? <div className="media-grid">{filtered.map(item => <article className="media-card" key={item.id}><div className="media-preview">{item.mime_type.startsWith('image/') ? <img src={mediaUrl(item.url)} alt={item.alt_text || item.filename} loading="lazy" decoding="async" /> : <div className="pdf-preview"><FileText size={30} /><span>PDF</span></div>}<button className="media-delete" onClick={() => remove(item)} title="Delete asset" aria-label={`Delete ${item.filename}`}><Trash2 size={15} /></button></div><div className="media-info"><strong title={item.filename}>{item.filename}</strong><div><span>{formatBytes(item.size_bytes)}</span><span>#{item.id}</span></div>{item.mime_type.startsWith('image/') && <div className="media-alt-editor"><label htmlFor={`media-alt-${item.id}`}>Alternative text</label><input id={`media-alt-${item.id}`} value={altDrafts[item.id] ?? item.alt_text ?? ''} onChange={event => setAltDrafts(current => ({ ...current, [item.id]: event.target.value }))} placeholder="Describe the image for accessibility" maxLength={255} /><button type="button" className="button button-secondary" onClick={() => void saveAlt(item)} disabled={savingAlt === item.id}>{savingAlt === item.id ? 'Saving…' : 'Save alt text'}</button></div>}</div></article>)}</div> : <div className="empty-state"><div className="empty-icon"><FileImage size={20} /></div><strong>{search ? 'No matching files' : 'Your media library is empty'}</strong><span>{search ? 'Try another filename.' : 'Upload an image or PDF to get started.'}</span><label className="button button-secondary upload-button">Choose files<input type="file" multiple onChange={upload} /></label></div>}
    </section></div>
}
