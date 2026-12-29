import { FormEvent, useEffect, useState } from 'react'
import { Globe2, KeyRound, Save, Settings2, ShieldCheck } from 'lucide-react'
import QRCode from 'qrcode'
import { api } from '../api/client'
import type { AdminMeResponse, MessageResponse, MfaSetupResponse, SettingsInput, SettingsResponse as ApiSettingsResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'
import { useAuth } from '../auth/AuthContext'
import { useNavigate } from 'react-router-dom'

type GeneralSettings = { website_title: string; website_description: string; default_language: 'en' | 'ar'; allow_arabic: boolean; footer_text: string }
type SeoSettings = { title: string; description: string; canonical_url: string }
type SettingsResponse = ApiSettingsResponse

export default function SettingsPage() {
  const { logout } = useAuth()
  const navigate = useNavigate()
  const [general, setGeneral] = useState<GeneralSettings>({ website_title: '', website_description: '', default_language: 'en', allow_arabic: true, footer_text: '' })
  const [seo, setSeo] = useState<SeoSettings>({ title: '', description: '', canonical_url: '' })
  const [password, setPassword] = useState({ current_password: '', new_password: '', confirm: '' })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [mfaOverride, setMfaOverride] = useState<boolean | null>(null)
  const [mfaSecret, setMfaSecret] = useState('')
  const [mfaUri, setMfaUri] = useState('')
  const [mfaQr, setMfaQr] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaPassword, setMfaPassword] = useState('')
  const [mfaBusy, setMfaBusy] = useState(false)
  const meQuery = useApiQuery<AdminMeResponse>(queryKeys.authMe, '/auth/me', { staleTime: 15_000 })
  const settingsQuery = useApiQuery<SettingsResponse>(queryKeys.admin('settings'), '/admin/settings', { staleTime: 15_000 })
  const loading = settingsQuery.isPending
  const mfaEnabled = mfaOverride ?? (meQuery.data ? Boolean(meQuery.data.mfa_enabled) : null)
  const initialized = useState(() => ({ done: false }))[0]
  useEffect(() => {
    if (!settingsQuery.data || initialized.done) return
    initialized.done = true
    const data = settingsQuery.data
    // English is the fixed default language (product decision); any stored
    // default_language is ignored and re-saved as 'en'.
    if (data.general) setGeneral(current => ({ ...current, ...Object.fromEntries(Object.entries(data.general || {}).filter(([, value]) => value !== null)), default_language: 'en' } as GeneralSettings))
    if (data.seo) setSeo(current => ({ ...current, ...Object.fromEntries(Object.entries(data.seo || {}).filter(([, value]) => value !== null)) } as SeoSettings))
  }, [initialized, settingsQuery.data])
  useEffect(() => { if (settingsQuery.error) setError(current => current || settingsQuery.error.message) }, [settingsQuery.error])
  const saveSettings = async (event: FormEvent) => { event.preventDefault(); setSaving(true); setError(''); setSuccess(''); try { await api.put<SettingsResponse>('/admin/settings', { general, seo } satisfies SettingsInput); setSuccess('Website settings saved successfully.') } catch (err) { setError(err instanceof Error ? err.message : 'Unable to save settings') } finally { setSaving(false) } }
  const changePassword = async (event: FormEvent) => { event.preventDefault(); setError(''); setSuccess(''); if (password.new_password !== password.confirm) { setError('The new password and confirmation do not match.'); return } try { await api.post<MessageResponse>('/auth/change-password', { current_password: password.current_password, new_password: password.new_password }); await logout(); navigate('/admin/login', { replace: true }) } catch (err) { setError(err instanceof Error ? err.message : 'Unable to change password') } }
  const mfaSetup = async () => { setMfaBusy(true); setError(''); setSuccess(''); try { const { data } = await api.post<MfaSetupResponse>('/auth/mfa/setup'); setMfaSecret(data.secret); setMfaUri(data.provisioning_uri); setMfaQr(await QRCode.toDataURL(data.provisioning_uri, { width: 220, margin: 1 })) } catch (err) { setError(err instanceof Error ? err.message : 'Unable to start MFA setup') } finally { setMfaBusy(false) } }
  const mfaEnable = async (event: FormEvent) => { event.preventDefault(); setMfaBusy(true); setError(''); try { await api.post<MessageResponse>('/auth/mfa/enable', { code: mfaCode }); setMfaOverride(true); setMfaSecret(''); setMfaUri(''); setMfaQr(''); setMfaCode(''); await logout(); navigate('/admin/login', { replace: true }) } catch (err) { setError(err instanceof Error ? err.message : 'Unable to enable MFA') } finally { setMfaBusy(false) } }
  const mfaDisable = async (event: FormEvent) => { event.preventDefault(); setMfaBusy(true); setError(''); try { await api.post<MessageResponse>('/auth/mfa/disable', { password: mfaPassword, code: mfaCode }); setMfaOverride(false); setMfaPassword(''); setMfaCode(''); await logout(); navigate('/admin/login', { replace: true }) } catch (err) { setError(err instanceof Error ? err.message : 'Unable to disable MFA') } finally { setMfaBusy(false) } }
  if (loading) return <div className="table-loading"><span className="spinner" /> Loading settings…</div>
  return <div className="page-stack"><div className="page-heading"><div><span className="eyebrow">CONFIGURATION</span><h1>Website settings</h1><p>Manage global website details, search appearance and account security.</p></div><div className="profile-page-icon"><Settings2 size={22} /></div></div>
    {error && <div className="alert alert-error">{error}</div>}{success && <div className="alert alert-success">{success}</div>}
    <form onSubmit={saveSettings} className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">01 / WEBSITE</span><h2>General settings</h2><p>These values are available to public pages and metadata.</p></div><Globe2 size={19} className="muted-icon" /></div><div className="profile-form-grid"><label className="field-block">Website title<input value={general.website_title} onChange={e => setGeneral(s => ({ ...s, website_title: e.target.value }))} placeholder="Your name — Portfolio" /></label><div className="field-block"><span>Default language</span><p className="muted">English. Visitors can switch to Arabic when the switch below is enabled.</p></div><label className="field-block field-wide">Website description<textarea rows={3} value={general.website_description} onChange={e => setGeneral(s => ({ ...s, website_description: e.target.value }))} /></label><label className="field-block field-wide">Footer text<input value={general.footer_text} onChange={e => setGeneral(s => ({ ...s, footer_text: e.target.value }))} /></label><label className="checkbox-label"><input type="checkbox" checked={Boolean(general.allow_arabic)} onChange={e => setGeneral(s => ({ ...s, allow_arabic: e.target.checked }))} /><span className="checkbox-visual" /><span><strong>Enable Arabic language switch</strong><small>Allow visitors to switch between Arabic and English.</small></span></label></div><div className="form-actions"><span>Changes take effect when saved.</span><button className="button button-primary" disabled={saving}><Save size={16} /> {saving ? 'Saving…' : 'Save settings'}</button></div></form>
    <form onSubmit={saveSettings} className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">02 / SEARCH VISIBILITY</span><h2>Default SEO metadata</h2><p>Used as fallback metadata when a page does not define its own.</p></div></div><div className="profile-form-grid"><label className="field-block">Default SEO title<input value={seo.title} onChange={e => setSeo(s => ({ ...s, title: e.target.value }))} /></label><label className="field-block">Canonical website URL<input value={seo.canonical_url} onChange={e => setSeo(s => ({ ...s, canonical_url: e.target.value }))} placeholder="https://example.com" /></label><label className="field-block field-wide">Default SEO description<textarea rows={3} value={seo.description} onChange={e => setSeo(s => ({ ...s, description: e.target.value }))} /></label></div><div className="form-actions"><span>Page-specific metadata overrides these defaults.</span><button className="button button-primary" disabled={saving}><Save size={16} /> Save SEO settings</button></div></form>
    <form onSubmit={changePassword} className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">03 / ACCOUNT SECURITY</span><h2>Change administrator password</h2><p>Choose a strong password with at least 12 characters.</p></div><KeyRound size={19} className="muted-icon" /></div><div className="profile-form-grid"><label className="field-block">Current password<input type="password" autoComplete="current-password" required value={password.current_password} onChange={e => setPassword(p => ({ ...p, current_password: e.target.value }))} /></label><label className="field-block">New password<input type="password" autoComplete="new-password" minLength={12} required value={password.new_password} onChange={e => setPassword(p => ({ ...p, new_password: e.target.value }))} /></label><label className="field-block">Confirm new password<input type="password" autoComplete="new-password" minLength={12} required value={password.confirm} onChange={e => setPassword(p => ({ ...p, confirm: e.target.value }))} /></label></div><div className="form-actions"><span>Passwords are hashed on the server.</span><button className="button button-secondary"><KeyRound size={15} /> Update password</button></div></form>
    <section className="panel form-panel"><div className="form-section-heading"><div><span className="eyebrow">04 / TWO-FACTOR AUTHENTICATION</span><h2>Authenticator app (MFA)</h2><p>{mfaEnabled === null ? 'MFA status unavailable.' : mfaEnabled ? 'MFA is enabled. Disabling it requires your password and a current code, then signs you out.' : 'Protect sign-in with a time-based code from your authenticator app.'}</p></div><ShieldCheck size={19} className="muted-icon" /></div>
      {mfaEnabled === false && !mfaSecret && <div className="form-actions"><span>The secret is shown once during setup.</span><button type="button" className="button button-primary" disabled={mfaBusy} onClick={() => void mfaSetup()}>{mfaBusy ? 'Preparing…' : 'Set up MFA'}</button></div>}
      {mfaSecret && <form onSubmit={mfaEnable}><div className="profile-form-grid">
        {mfaQr && <div className="field-block"><span>Scan with your authenticator app</span><img src={mfaQr} alt="MFA enrolment QR code" width={220} height={220} /></div>}
        <label className="field-block">Secret (manual entry)<input readOnly value={mfaSecret} autoComplete="off" /></label>
        <label className="field-block field-wide">otpauth URI<input readOnly value={mfaUri} autoComplete="off" /></label>
        <label className="field-block">Confirmation code<input inputMode="numeric" autoComplete="one-time-code" required value={mfaCode} onChange={e => setMfaCode(e.target.value)} placeholder="123456" /></label>
      </div><div className="form-actions"><span>Enabling MFA signs you out; sign in again with your code.</span><button className="button button-primary" disabled={mfaBusy}>{mfaBusy ? 'Verifying…' : 'Confirm and enable MFA'}</button></div></form>}
      {mfaEnabled && <form onSubmit={mfaDisable}><div className="profile-form-grid">
        <label className="field-block">Current password<input type="password" autoComplete="current-password" required value={mfaPassword} onChange={e => setMfaPassword(e.target.value)} /></label>
        <label className="field-block">Authenticator code<input inputMode="numeric" autoComplete="one-time-code" required value={mfaCode} onChange={e => setMfaCode(e.target.value)} placeholder="123456" /></label>
      </div><div className="form-actions"><span>Disabling MFA signs you out.</span><button className="button button-danger" disabled={mfaBusy}>{mfaBusy ? 'Disabling…' : 'Disable MFA'}</button></div></form>}
    </section>

  </div>
}
