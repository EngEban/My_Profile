import { FormEvent, useEffect, useRef, useState } from 'react'
import { Save, UserRound, ImagePlus } from 'lucide-react'
import { api } from '../api/client'
import type { MediaPageResponse, ProfileInput, ProfileResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'

const textFields = [
  ['display_name', 'Display name', 'text'], ['display_name_ar', 'Display name (Arabic)', 'text'],
  ['professional_title', 'Professional title', 'text'], ['professional_title_ar', 'Professional title (Arabic)', 'text'],
  ['headline', 'Homepage headline', 'text'], ['headline_ar', 'Homepage headline (Arabic)', 'text'],
  ['email', 'Public contact email', 'text'], ['phone', 'Phone number', 'text'], ['location', 'Location', 'text'], ['location_ar', 'Location (Arabic)', 'text'],
  ['bio', 'Short biography', 'textarea'], ['bio_ar', 'Short biography (Arabic)', 'textarea'],
  ['about', 'About me', 'textarea'], ['about_ar', 'About me (Arabic)', 'textarea'], ['professional_summary', 'Professional summary', 'textarea'], ['professional_summary_ar', 'Professional summary (Arabic)', 'textarea'],
] as const

type ProfileForm = Record<string, string | number | null>
type ProfileApiResponse = ProfileResponse

const profilePayloadKeys = [
  'display_name', 'display_name_ar', 'professional_title', 'professional_title_ar', 'headline', 'headline_ar',
  'bio', 'bio_ar', 'about', 'about_ar', 'professional_summary', 'professional_summary_ar', 'location', 'location_ar', 'email', 'phone',
  'avatar_media_id', 'cv_media_id', 'interests', 'interests_ar', 'career_goals', 'career_goals_ar', 'social_links', 'homepage_sections',
]

type SocialLink = { label?: string; platform?: string; url?: string; [key: string]: unknown }
// Homepage section keys actually read by PublicHome (note: 'research', not
// the old JSON example's 'articles').
const homepageSectionKeys = [
  ['projects', 'Selected work (projects)'], ['about', 'About band'],
  ['skills', 'Skills'], ['research', 'Research & writing'], ['contact', 'Contact call-to-action'],
] as const

export default function ProfilePage() {
  const [form, setForm] = useState<ProfileForm>({})
  const [socialLinks, setSocialLinks] = useState<SocialLink[]>([])
  const [homepageSections, setHomepageSections] = useState<Record<string, boolean>>({})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const profileQuery = useApiQuery<ProfileApiResponse>(queryKeys.admin('profile'), '/admin/profile', { staleTime: 15_000 })
  const mediaQuery = useApiQuery<MediaPageResponse>(queryKeys.admin('media', { page_size: 200 }), '/admin/media', { params: { page_size: 200 }, staleTime: 15_000 })
  const media = mediaQuery.data?.items || []
  const loading = profileQuery.isPending || mediaQuery.isPending
  const initialized = useRef(false)
  useEffect(() => {
    if (!profileQuery.data || initialized.current) return
    initialized.current = true
    const profile = profileQuery.data
    setForm({ ...profile, interests: (profile.interests || []).join(', '), interests_ar: (profile.interests_ar || []).join(', '), career_goals: (profile.career_goals || []).join(', '), career_goals_ar: (profile.career_goals_ar || []).join(', ') } as unknown as ProfileForm)
    setSocialLinks((profile.social_links || []) as SocialLink[])
    setHomepageSections(profile.homepage_sections || {})
  }, [profileQuery.data])
  useEffect(() => {
    const queryError = profileQuery.error || mediaQuery.error
    if (queryError) setError(current => current || queryError.message)
  }, [mediaQuery.error, profileQuery.error])
  const update = (key: string, value: string | number | null) => setForm(f => ({ ...f, [key]: value }))
  const save = async (event: FormEvent) => {
    event.preventDefault(); setSaving(true); setError(''); setMessage('')
    try {
      const payload: Record<string, unknown> = Object.fromEntries(profilePayloadKeys.map(key => [key, form[key]]))
      for (const key of ['interests', 'interests_ar', 'career_goals', 'career_goals_ar']) payload[key] = String(payload[key] || '').split(',').map(value => value.trim()).filter(Boolean)
      payload.social_links = socialLinks
        .map(link => ({ ...link, label: String(link.label || '').trim(), platform: String(link.platform || '').trim(), url: String(link.url || '').trim() }))
        .filter(link => link.url || link.label || link.platform)
      payload.homepage_sections = homepageSections
      for (const key of ['avatar_media_id', 'cv_media_id']) payload[key] = payload[key] ? Number(payload[key]) : null
      await api.put<ProfileResponse>('/admin/profile', payload as ProfileInput); setMessage('Profile updated. Changes are now available to the public website.')
    } catch (err) { setError(err instanceof Error ? err.message : 'Unable to save profile') } finally { setSaving(false) }
  }
  if (loading) return <div className="table-loading"><span className="spinner" /> Loading profile…</div>
  return <div className="page-stack"><div className="page-heading"><div><span className="eyebrow">PERSONAL BRAND</span><h1>Profile management</h1><p>Control the identity and personal information displayed across your public portfolio.</p></div><div className="profile-page-icon"><UserRound size={22} /></div></div>
    <form className="page-stack" onSubmit={save}>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">01 / IDENTITY</span><h2>Professional identity</h2><p>Your name, titles and first-impression messaging.</p></div></div><div className="profile-form-grid">{textFields.slice(0, 6).map(([key, label]) => <label className="field-block" key={key}>{label}<input dir={key.endsWith('_ar') ? 'rtl' : undefined} lang={key.endsWith('_ar') ? 'ar' : undefined} value={form[key] || ''} onChange={e => update(key, e.target.value)} /></label>)}</div></section>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">02 / BIOGRAPHY</span><h2>Your professional story</h2><p>Write the content that appears on your home and about pages.</p></div></div><div className="profile-form-grid">{textFields.slice(6).map(([key, label, type]) => <label className={`field-block ${type === 'textarea' ? 'field-wide' : ''}`} key={key}>{label}{type === 'textarea' ? <textarea rows={4} dir={key.endsWith('_ar') ? 'rtl' : undefined} lang={key.endsWith('_ar') ? 'ar' : undefined} value={form[key] || ''} onChange={e => update(key, e.target.value)} /> : <input dir={key.endsWith('_ar') ? 'rtl' : undefined} lang={key.endsWith('_ar') ? 'ar' : undefined} value={form[key] || ''} onChange={e => update(key, e.target.value)} />}</label>)}</div></section>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">03 / MEDIA</span><h2>Profile photo & CV</h2><p>Select files from your central media library. Upload new assets in Media Library.</p></div><a href="/admin/media" className="text-link"><ImagePlus size={15} /> Open media library</a></div><div className="profile-form-grid"><label className="field-block">Profile photo<select value={form.avatar_media_id || ''} onChange={e => update('avatar_media_id', e.target.value)}><option value="">No image selected</option>{media.filter(m => m.mime_type.startsWith('image/')).map(m => <option value={m.id} key={m.id}>{m.filename}</option>)}</select></label><label className="field-block">CV / Resume PDF<select value={form.cv_media_id || ''} onChange={e => update('cv_media_id', e.target.value)}><option value="">No CV selected</option>{media.filter(m => m.mime_type === 'application/pdf').map(m => <option value={m.id} key={m.id}>{m.filename}</option>)}</select></label></div></section>
      <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">04 / INTERESTS & LINKS</span><h2>Professional details</h2><p>Comma-separated lists are converted into structured data.</p></div></div><div className="profile-form-grid"><label className="field-block">Technical interests<input value={form.interests || ''} onChange={e => update('interests', e.target.value)} placeholder="AI, Backend engineering, RAG" /></label><label className="field-block">Technical interests (Arabic)<input dir="rtl" lang="ar" value={form.interests_ar || ''} onChange={e => update('interests_ar', e.target.value)} /></label><label className="field-block">Career goals<textarea rows={3} value={form.career_goals || ''} onChange={e => update('career_goals', e.target.value)} /></label><label className="field-block">Career goals (Arabic)<textarea rows={3} dir="rtl" lang="ar" value={form.career_goals_ar || ''} onChange={e => update('career_goals_ar', e.target.value)} /></label><div className="field-block field-wide"><span>Social links</span>
          {socialLinks.map((link, index) => <div className="social-link-row" key={index}>
            <input aria-label={`Social link ${index + 1} label`} placeholder="Label (e.g. GitHub)" value={String(link.label || '')} onChange={e => setSocialLinks(rows => rows.map((row, i) => i === index ? { ...row, label: e.target.value } : row))} />
            <input aria-label={`Social link ${index + 1} platform`} placeholder="Platform (optional)" value={String(link.platform || '')} onChange={e => setSocialLinks(rows => rows.map((row, i) => i === index ? { ...row, platform: e.target.value } : row))} />
            <input aria-label={`Social link ${index + 1} URL`} placeholder="https://…" value={String(link.url || '')} onChange={e => setSocialLinks(rows => rows.map((row, i) => i === index ? { ...row, url: e.target.value } : row))} />
            <button type="button" className="button button-quiet" onClick={() => setSocialLinks(rows => rows.filter((_, i) => i !== index))}>Remove</button>
          </div>)}
          <button type="button" className="button button-secondary" onClick={() => setSocialLinks(rows => [...rows, { label: '', platform: '', url: '' }])}>Add social link</button>
        </div>
        <div className="field-block field-wide"><span>Homepage sections</span>
          {homepageSectionKeys.map(([key, label]) => <label className="checkbox-label" key={key}>
            <input type="checkbox" checked={homepageSections[key] !== false} onChange={e => setHomepageSections(sections => ({ ...sections, [key]: e.target.checked }))} />
            <span className="checkbox-visual" /><span><strong>{label}</strong></span>
          </label>)}
          <small>Unchecked sections are hidden on the homepage. All sections show by default.</small>
        </div></div></section>
      {error && <div className="alert alert-error">{error}</div>}{message && <div className="alert alert-success">{message}</div>}
      <div className="form-actions"><span>All fields are stored in your database.</span><button className="button button-primary" disabled={saving}><Save size={16} /> {saving ? 'Saving…' : 'Save profile'}</button></div>
    </form>
  </div>
}
