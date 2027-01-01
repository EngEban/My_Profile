import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Check, Eye, EyeOff, FileText, ImagePlus, Save, X } from 'lucide-react'
import Markdown from './Markdown'
import ConfirmDialog from './ConfirmDialog'
import { useModalFocus } from './useModalFocus'
import { fieldErrorsFromError, mediaUrl, type FieldErrors } from '../api/client'
import type { MediaPageResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'
import type { FieldDefinition } from '../pages/resourceConfig'

type FormValue = string | number | boolean | number[]
type FormState = Record<string, FormValue>
type Props = {
  title: string
  fields: FieldDefinition[]
  initial?: Record<string, unknown>
  onClose: () => void
  onSave: (payload: Record<string, unknown>) => Promise<void>
  saving: boolean
}

function initialForm(fields: FieldDefinition[], initial?: Record<string, unknown>): FormState {
  const defaults: FormState = {}
  fields.forEach(field => {
    if (field.type === 'checkbox') defaults[field.name] = false
    else if (field.type === 'number') defaults[field.name] = field.name === 'reading_time' ? 1 : ''
    else if (field.type === 'media-multiple') defaults[field.name] = []
    else if (field.type === 'json' || field.type === 'tags') defaults[field.name] = field.type === 'json' ? '[]' : ''
    else if (field.type === 'select') defaults[field.name] = field.options?.[0] || ''
    else defaults[field.name] = ''
    const existing = initial?.[field.name]
    if (existing === undefined || existing === null) return
    if (field.type === 'tags' && Array.isArray(existing)) defaults[field.name] = existing.map(value => String(value)).join(', ')
    else if (field.type === 'json') defaults[field.name] = typeof existing === 'string' ? existing : JSON.stringify(existing, null, 2)
    else if (field.type === 'media-multiple' && Array.isArray(existing)) defaults[field.name] = existing.map(Number).filter(Number.isFinite)
    else if (typeof existing === 'string' || typeof existing === 'number' || typeof existing === 'boolean') defaults[field.name] = existing
  })
  return defaults
}

function toText(value: FormValue | undefined): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
}

export default function ContentEditor({ title, fields, initial, onClose, onSave, saving }: Props) {
  const [form, setForm] = useState<FormState>(() => initialForm(fields, initial))
  const mediaQuery = useApiQuery<MediaPageResponse>(queryKeys.admin('media', { page_size: 200 }), '/admin/media', { params: { page_size: 200 }, staleTime: 15_000 })
  const media = mediaQuery.data?.items || []
  const [preview, setPreview] = useState<Record<string, boolean>>({})
  const [formError, setFormError] = useState('')
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [fullPreview, setFullPreview] = useState(false)
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const editorRef = useRef<HTMLDivElement>(null)
  const previewRef = useRef<HTMLElement>(null)
  const initialSnapshot = useRef('')
  const isDirty = () => initialSnapshot.current !== '' && JSON.stringify(form) !== initialSnapshot.current
  const requestClose = () => { if (!isDirty()) onClose(); else setConfirmDiscard(true) }
  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => { if (isDirty()) e.preventDefault() }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  })
  // Focus trap + scroll lock + Escape scoped to the topmost modal: the
  // preview's Escape closes only the preview, never the editor beneath.
  useModalFocus(editorRef, true, requestClose)
  useModalFocus(previewRef, fullPreview, () => setFullPreview(false))

  useEffect(() => { initialSnapshot.current = JSON.stringify(initialForm(fields, initial)) }, [])

  const update = (key: string, value: FormValue) => { setForm(current => ({ ...current, [key]: value })); setFieldErrors(current => ({ ...current, [key]: '' })) }
  const previewText = (key: string, fallbackKey?: string) => {
    const primary = toText(form[key])
    return primary.trim() ? primary : fallbackKey ? toText(form[fallbackKey]) : ''
  }
  const previewTitle = previewText('title_ar', 'title') || previewText('name') || previewText('role') || title
  const previewSummary = previewText('excerpt_ar', 'excerpt') || previewText('abstract_ar', 'abstract')
  const previewSections = [
    ['Overview', previewText('description_ar', 'description') || previewText('content_ar', 'content') || previewText('abstract_ar', 'abstract')],
    ['Problem', previewText('problem_ar', 'problem')],
    ['Solution', previewText('solution_ar', 'solution')],
    ['My contribution', previewText('contribution_ar', 'contribution')],
    ['Architecture', previewText('architecture_ar', 'architecture')],
    ['Engineering decisions', previewText('engineering_decisions_ar', 'engineering_decisions')],
    ['Challenges', previewText('challenges_ar', 'challenges')],
    ['Results', previewText('results_ar', 'results')],
    ['Methodology', previewText('methodology')],
    ['Key findings', previewText('findings')],
  ].filter((entry): entry is [string, string] => Boolean(entry[1]?.trim()))
  const previewCover = media.find(item => item.id === Number(form.cover_media_id))
  const previewTags = ['technologies', 'tags', 'features'].flatMap(key => {
    const value = form[key]
    if (Array.isArray(value)) return value.map(String)
    if (typeof value === 'string') return value.split(',').map(item => item.trim()).filter(Boolean)
    return []
  })

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFormError(''); setFieldErrors({})
    const payload: Record<string, unknown> = Object.fromEntries(fields.map(field => [field.name, form[field.name]]))
    try {
      fields.forEach(field => {
        if (field.type === 'tags') {
          const rawValues = toText(form[field.name]).split(',').map(value => value.trim()).filter(Boolean)
          payload[field.name] = rawValues.map(value => field.name === 'media_ids' || field.name === 'related_project_ids' ? Number(value) : value)
            .filter((value): value is string | number => typeof value !== 'number' || Number.isFinite(value))
        }
        if (field.type === 'number') {
          const raw = form[field.name]
          const emptyValue = raw === '' || raw === null || raw === undefined
          payload[field.name] = emptyValue ? (field.name === 'proficiency' ? null : field.name === 'reading_time' ? 1 : 0) : Number(raw)
        }
        if (field.type === 'media') {
          const raw = form[field.name]
          payload[field.name] = raw === '' || raw === undefined ? null : Number(raw)
        }
        if (field.type === 'media-multiple') {
          const raw = form[field.name]
          payload[field.name] = Array.isArray(raw) ? raw.map(Number).filter(Number.isFinite) : []
        }
        if (field.type === 'json') payload[field.name] = JSON.parse(toText(form[field.name]) || '[]') as unknown
      })
      await onSave(payload)
    } catch (error) {
      setFieldErrors(fieldErrorsFromError(error))
      setFormError(error instanceof Error ? error.message : 'Please check the form values and try again.')
    }
  }

  return <><ConfirmDialog open={confirmDiscard} title="Discard changes" confirmLabel="Discard" message="Discard unsaved changes?" onCancel={() => setConfirmDiscard(false)} onConfirm={() => { setConfirmDiscard(false); onClose() }} /><div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) requestClose() }}><div ref={editorRef} className="editor-modal" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}>
    <div className="editor-header"><div><span className="eyebrow">CONTENT WORKSPACE</span><h2>{title}</h2><p>Fill in the details below. Preview the complete entry before saving or publishing.</p></div><div className="editor-header-actions"><button type="button" className="button button-secondary" onClick={() => setFullPreview(true)}><Eye size={15} /> Preview entry</button><button type="button" className="icon-button" onClick={requestClose} aria-label="Close editor"><X size={20} /></button></div></div>
    <form onSubmit={submit} className="editor-form"><div className="editor-fields">{fields.map(field => {
      const value = form[field.name]
      const textValue = toText(value)
      return <div key={field.name} className={`editor-field ${field.wide ? 'wide' : ''} ${field.type === 'checkbox' ? 'checkbox-field' : ''}`}>
        {field.type === 'checkbox' ? <label className="checkbox-label"><input type="checkbox" checked={Boolean(value)} onChange={event => update(field.name, event.target.checked)} /><span className="checkbox-visual"><Check size={13} /></span><span><strong>{field.label}</strong>{field.help && <small>{field.help}</small>}</span></label> : <>
          <label htmlFor={`field-${field.name}`}>{field.label}{field.required && <span className="required-star"> *</span>}</label>
          {field.type === 'json' ? (() => {
            let rows: Array<{ label?: string; url?: string }> = []
            try { const parsed = JSON.parse(textValue || '[]'); if (Array.isArray(parsed)) rows = parsed } catch { rows = [] }
            const writeRows = (next: Array<{ label?: string; url?: string }>) => update(field.name, JSON.stringify(next))
            return <div className="references-editor">
              {rows.map((row, index) => <div className="social-link-row" key={index}>
                <input aria-label={`Reference ${index + 1} label`} placeholder="Label" value={row.label || ''} onChange={event => writeRows(rows.map((item, i) => i === index ? { ...item, label: event.target.value } : item))} />
                <input aria-label={`Reference ${index + 1} URL`} placeholder="https://…" value={row.url || ''} onChange={event => writeRows(rows.map((item, i) => i === index ? { ...item, url: event.target.value } : item))} />
                <button type="button" className="button button-quiet" onClick={() => writeRows(rows.filter((_, i) => i !== index))}>Remove</button>
              </div>)}
              <button type="button" className="button button-secondary" onClick={() => writeRows([...rows, { label: '', url: '' }])}>Add reference</button>
            </div>
          })() : field.type === 'textarea' || field.type === 'markdown' ? <>
            {field.type === 'markdown' && <div className="editor-tools"><span><FileText size={13} /> Markdown supported</span><button type="button" onClick={() => setPreview(current => ({ ...current, [field.name]: !current[field.name] }))}>{preview[field.name] ? <><EyeOff size={13} /> Edit</> : <><Eye size={13} /> Preview</>}</button></div>}
            {preview[field.name] ? <div className="markdown-preview public-site identity-preview"><Markdown>{textValue || '*Nothing to preview yet.*'}</Markdown></div> : <textarea id={`field-${field.name}`} dir={field.name.endsWith('_ar') ? 'rtl' : undefined} lang={field.name.endsWith('_ar') ? 'ar' : undefined} rows={field.type === 'markdown' ? 8 : 3} value={textValue} onChange={event => update(field.name, event.target.value)} placeholder={field.placeholder || (field.type === 'markdown' ? 'Write using Markdown…' : '')} />}
          </> : field.type === 'select' ? <select id={`field-${field.name}`} value={textValue} onChange={event => update(field.name, event.target.value)}><option value="">Select…</option>{field.options?.map(option => <option key={option} value={option}>{option}</option>)}</select>
            : field.type === 'media' ? <div className="media-select-wrap"><select id={`field-${field.name}`} value={textValue} onChange={event => update(field.name, event.target.value)}><option value="">No media selected</option>{media.filter(item => field.name === 'pdf_media_id' ? item.mime_type === 'application/pdf' : field.name === 'video_media_id' ? item.mime_type.startsWith('video/') : item.mime_type.startsWith('image/')).map(item => <option value={item.id} key={item.id}>{item.filename} (#{item.id})</option>)}</select><a href="/admin/media" target="_blank" rel="noreferrer" className="media-add-link"><ImagePlus size={14} /> Upload media</a></div>
              : field.type === 'media-multiple' ? <div className="media-multi-picker">{media.filter(item => item.mime_type.startsWith('image/')).length ? media.filter(item => item.mime_type.startsWith('image/')).map(item => {
                const selectedIds: number[] = Array.isArray(value) ? value as number[] : []
                const selected = selectedIds.includes(item.id)
                return <label key={item.id} className={selected ? 'selected' : ''}><input type="checkbox" checked={selected} onChange={event => update(field.name, event.target.checked ? [...selectedIds, item.id] : selectedIds.filter(id => id !== item.id))} /><img src={mediaUrl(item.url)} alt={item.filename} /><span>{item.filename}</span></label>
              }) : <p>No images uploaded yet. Add images in the Media Library first.</p>}</div>
                : field.type === 'tags' ? <input id={`field-${field.name}`} value={textValue} onChange={event => update(field.name, event.target.value)} placeholder={field.placeholder || 'Enter values separated by commas'} />
                  : <input id={`field-${field.name}`} type={field.type === 'number' ? 'number' : field.type === 'date' ? 'date' : 'text'} lang={field.type === 'number' || field.type === 'date' ? 'en' : field.name.endsWith('_ar') ? 'ar' : undefined} dir={field.type === 'number' || field.type === 'date' ? 'ltr' : field.name.endsWith('_ar') ? 'rtl' : undefined} min={field.type === 'number' && field.name === 'proficiency' ? 0 : undefined} max={field.type === 'number' && field.name === 'proficiency' ? 100 : undefined} value={textValue} onChange={event => update(field.name, event.target.value)} placeholder={field.placeholder || ''} required={field.required} />}
          {fieldErrors[field.name] && <small className="form-error" role="alert">{fieldErrors[field.name]}</small>}
          {field.help && <small className="field-help">{field.help}</small>}
        </>}
      </div>
    })}</div>
      {formError && <div className="alert alert-error">{formError}</div>}
      <div className="editor-footer"><span className="save-hint">Changes are saved to your database.</span><div><button type="button" className="button button-quiet" onClick={requestClose}>Cancel</button><button className="button button-primary" disabled={saving}><Save size={16} /> {saving ? 'Saving…' : 'Save changes'}</button></div></div>
    </form>
  </div></div>
  {fullPreview && <div className="modal-backdrop editor-preview-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) setFullPreview(false) }}><article ref={previewRef} className="content-entry-preview public-site identity-preview" role="dialog" aria-modal="true" aria-label="Content preview" tabIndex={-1}><header><div><span className="eyebrow">PRE-PUBLISH PREVIEW</span><h1>{previewTitle}</h1><p>{previewSummary}</p></div><button type="button" className="icon-button" onClick={() => setFullPreview(false)} aria-label="Close preview"><X size={20} /></button></header>{previewCover && <img className="content-entry-preview-cover" src={mediaUrl(previewCover.url)} alt={previewCover.filename} />}{previewTags.length > 0 && <div className="detail-tags">{previewTags.slice(0, 12).map((tag, index) => <span key={`${tag}-${index}`}>{tag}</span>)}</div>}{previewSections.length > 0 ? previewSections.map(([sectionTitle, content]) => <section className="case-study-section" key={sectionTitle}><h2>{sectionTitle}</h2><div className="case-study-copy"><Markdown>{content}</Markdown></div></section>) : <p className="page-builder-empty">Add a summary or content section to see a preview.</p>}<footer><button type="button" className="button button-secondary" onClick={() => setFullPreview(false)}>Back to editor</button></footer></article></div>}
  </>
}
