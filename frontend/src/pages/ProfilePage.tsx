import { FormEvent, useEffect, useState } from 'react'
import { Save, UserRound, ImagePlus } from 'lucide-react'
import { api, type PageResult } from '../api/client'

const textFields = [
  ['display_name', 'Display name', 'text'], ['display_name_ar', 'Display name (Arabic)', 'text'],
  ['professional_title', 'Professional title', 'text'], ['professional_title_ar', 'Professional title (Arabic)', 'text'],
  ['headline', 'Homepage headline', 'text'], ['headline_ar', 'Homepage headline (Arabic)', 'text'],
  ['email', 'Public contact email', 'text'], ['phone', 'Phone number', 'text'], ['location', 'Location', 'text'], ['location_ar', 'Location (Arabic)', 'text'],
  ['bio', 'Short biography', 'textarea'], ['bio_ar', 'Short biography (Arabic)', 'textarea'],
  ['about', 'About me', 'textarea'], ['about_ar', 'About me (Arabic)', 'textarea'], ['professional_summary', 'Professional summary', 'textarea'], ['professional_summary_ar', 'Professional summary (Arabic)', 'textarea'],
] as const

type ProfileForm = Record<string, string | number | null>
type MediaOption = { id: number; filename: string; mime_type: string }
type ProfileApiResponse = { display_name?: string; display_name_ar?: string; professional_title?: string; professional_title_ar?: string; headline?: string; headline_ar?: string; bio?: string; bio_ar?: string; about?: string; about_ar?: string; professional_summary?: string; professional_summary_ar?: string; location?: string; location_ar?: string; email?: string; phone?: string; avatar_media_id?: number | null; cv_media_id?: number | null; interests?: string[]; interests_ar?: string[]; career_goals?: string[]; career_goals_ar?: string[]; social_links?: Array<{ label?: string; platform?: string; url: string }>; homepage_sections?: Record<string, boolean> }

const profilePayloadKeys = [
  'display_name', 'display_name_ar', 'professional_title', 'professional_title_ar', 'headline', 'headline_ar',
  'bio', 'bio_ar', 'about', 'about_ar', 'professional_summary', 'professional_summary_ar', 'location', 'location_ar', 'email', 'phone',
  'avatar_media_id', 'cv_media_id', 'interests', 'interests_ar', 'career_goals', 'career_goals_ar', 'social_links', 'homepage_sections',
]

export default function ProfilePage() {
  const [form, setForm] = useState<ProfileForm>({})
  const [media, setMedia] = useState<MediaOption[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    Promise.allSettled([api.get<ProfileApiResponse>('/admin/profile'), api.get<PageResult<MediaOption>>('/admin/media?page_size=200')]).then(([profileResult, mediaResult]) => {
      if (profileResult.status === 'fulfilled') {
        const profile = profileResult.value.data
        setForm({ ...profile, interests: (profile.interests || []).join(', '), interests_ar: (profile.interests_ar || []).join(', '), career_goals: (profile.career_goals || []).join(', '), career_goals_ar: (profile.career_goals_ar || []).join(', '), social_links: JSON.stringify(profile.social_links || [], null, 2), homepage_sections: JSON.stringify(profile.homepage_sections || {}, null, 2) } as ProfileForm)
      } else {
        setError(profileResult.reason instanceof Error ? profileResult.reason.message : 'Unable to load profile data.')
      }
      if (mediaResult.status === 'fulfilled') setMedia(mediaResult.value.data.items || [])
      else setError(current => current || (mediaResult.reason instanceof Error ? mediaResult.reason.message : 'Unable to load media library.'))
    }).finally(() => setLoading(false))
  }, [])
  const update = (key: string, value: string | number | null) => setForm(f => ({ ...f, [key]: value }))
  const save = async (event: FormEvent) => {
    event.preventDefault(); setSaving(true); setError(''); setMessage('')
    try {
      const payload: Record<string, unknown> = Object.fromEntries(profilePayloadKeys.map(key => [key, form[key]]))
      for (const key of ['interests', 'interests_ar', 'career_goals', 'career_goals_ar']) payload[key] = String(payload[key] || '').split(',').map(value => value.trim()).filter(Boolean)
      payload.social_links = JSON.parse(String(payload.social_links || '[]'))
      payload.homepage_sections = JSON.parse(String(payload.homepage_sections || '{}'))
      for (const key of ['avatar_media_id', 'cv_media_id']) payload[key] = payload[key] ? Number(payload[key]) : null
      await api.put('/admin/profile', payload); setMessage('Profile updated. Changes are now available to the public website.')
    } catch (err) { setError(err instanceof Error ? err.message : 'Unable to save profile') } finally { setSaving(false) }
  }
  if (loading) return <div className="table-loading"><span className="spinner" /> Loading profile…</div>
  return <div className="page-stack"><div className="page-heading"><div><span className="eyebrow">PERSONAL BRAND</span><h1>Profile management</h1><p>Control the identity and personal information displayed across your public portfolio.</p></div><div className="profile-page-icon"><UserRound size={22} /></div></div>
    <form className="page-stack" onSubmit={save}>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">01 / IDENTITY</span><h2>Professional identity</h2><p>Your name, titles and first-impression messaging.</p></div></div><div className="profile-form-grid">{textFields.slice(0, 6).map(([key, label]) => <label className="field-block" key={key}>{label}<input value={form[key] || ''} onChange={e => update(key, e.target.value)} /></label>)}</div></section>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">02 / BIOGRAPHY</span><h2>Your professional story</h2><p>Write the content that appears on your home and about pages.</p></div></div><div className="profile-form-grid">{textFields.slice(6).map(([key, label, type]) => <label className={`field-block ${type === 'textarea' ? 'field-wide' : ''}`} key={key}>{label}{type === 'textarea' ? <textarea rows={4} value={form[key] || ''} onChange={e => update(key, e.target.value)} /> : <input value={form[key] || ''} onChange={e => update(key, e.target.value)} />}</label>)}</div></section>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">03 / MEDIA</span><h2>Profile photo & CV</h2><p>Select files from your central media library. Upload new assets in Media Library.</p></div><a href="/admin/media" className="text-link"><ImagePlus size={15} /> Open media library</a></div><div className="profile-form-grid"><label className="field-block">Profile photo<select value={form.avatar_media_id || ''} onChange={e => update('avatar_media_id', e.target.value)}><option value="">No image selected</option>{media.filter(m => m.mime_type.startsWith('image/')).map(m => <option value={m.id} key={m.id}>{m.filename}</option>)}</select></label><label className="field-block">CV / Resume PDF<select value={form.cv_media_id || ''} onChange={e => update('cv_media_id', e.target.value)}><option value="">No CV selected</option>{media.filter(m => m.mime_type === 'application/pdf').map(m => <option value={m.id} key={m.id}>{m.filename}</option>)}</select></label></div></section>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">04 / INTERESTS & LINKS</span><h2>Professional details</h2><p>Comma-separated lists are converted into structured data.</p></div></div><div className="profile-form-grid"><label className="field-block">Technical interests<input value={form.interests || ''} onChange={e => update('interests', e.target.value)} placeholder="AI, Backend engineering, RAG" /></label><label className="field-block">Technical interests (Arabic)<input value={form.interests_ar || ''} onChange={e => update('interests_ar', e.target.value)} /></label><label className="field-block">Career goals<textarea rows={3} value={form.career_goals || ''} onChange={e => update('career_goals', e.target.value)} /></label><label className="field-block">Career goals (Arabic)<textarea rows={3} value={form.career_goals_ar || ''} onChange={e => update('career_goals_ar', e.target.value)} /></label><label className="field-block field-wide">Social links (JSON)<textarea rows={5} value={form.social_links || '[]'} onChange={e => update('social_links', e.target.value)} /><small>Example: [{'{'}"label":"GitHub","url":"https://github.com/your-account"{'}'}]</small></label><label className="field-block field-wide">Homepage section visibility (JSON)<textarea rows={3} value={form.homepage_sections || '{}'} onChange={e => update('homepage_sections', e.target.value)} /><small>Example: {'{'}"projects": true, "research": true, "articles": true{'}'}</small></label></div></section>
      {error && <div className="alert alert-error">{error}</div>}{message && <div className="alert alert-success">{message}</div>}
      <div className="form-actions"><span>All fields are stored in your database.</span><button className="button button-primary" disabled={saving}><Save size={16} /> {saving ? 'Saving…' : 'Save profile'}</button></div>
    </form>
  </div>
}
