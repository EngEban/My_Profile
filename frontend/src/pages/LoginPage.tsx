import { FormEvent, useEffect, useState } from 'react'
import { ArrowRight, Eye, EyeOff, LockKeyhole, ShieldCheck } from 'lucide-react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'

export default function LoginPage() {
  const { admin, login, loading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  // Honour the page Protected sent us from (same-app admin paths only).
  const rawFrom = (location.state as { from?: unknown } | null)?.from
  const from = typeof rawFrom === 'string' && rawFrom.startsWith('/admin') && !rawFrom.startsWith('/admin/login') ? rawFrom : '/admin'
  // Admin is English/LTR even when arriving from an Arabic public page.
  useEffect(() => {
    document.documentElement.lang = 'en'
    document.documentElement.dir = 'ltr'
    document.title = 'Sign in | Portfolio CMS'
    let robots = document.head.querySelector<HTMLMetaElement>('meta[name="robots"]')
    if (!robots) { robots = document.createElement('meta'); robots.name = 'robots'; document.head.appendChild(robots) }
    robots.content = 'noindex, nofollow'
  }, [])
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [totpCode, setTotpCode] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  if (!loading && admin) return <Navigate to={from} replace />
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError(''); setSubmitting(true)
    try { await login(email, password, totpCode.trim() || undefined); navigate(from, { replace: true }) } catch (err) { setError(err instanceof Error ? err.message : 'Unable to sign in') } finally { setSubmitting(false) }
  }
  return <div className="login-page">
    <div className="login-visual"><div className="login-grid" /><div className="login-brand"><div className="brand-mark">P<span>.</span></div><span>PORTFOLIO CMS</span></div><div className="login-visual-copy"><span className="eyebrow-light">YOUR DIGITAL PRESENCE, WELL MANAGED</span><h1>One place to shape<br /><em>your next chapter.</em></h1><p>Manage your projects, research, writing and professional story through one focused workspace.</p><div className="login-visual-foot"><span className="visual-line" /> CONTENT MANAGEMENT SYSTEM <span>01 / 01</span></div></div><div className="orbit orbit-one" /><div className="orbit orbit-two" /></div>
    <div className="login-panel"><div className="login-panel-top"><span className="login-mobile-brand">P. / PORTFOLIO</span><span className="secure-label"><ShieldCheck size={15} /> SECURE ADMIN ACCESS</span></div><div className="login-form-wrap"><div className="login-icon"><LockKeyhole size={21} /></div><span className="eyebrow">WELCOME BACK</span><h2>Sign in to your<br />workspace.</h2><p className="muted">Use your administrator credentials to continue.</p>
      <form onSubmit={submit} className="login-form"><label>Email address<input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="admin@example.com" autoComplete="username" required /></label><label>Password<div className="password-input"><input type={showPassword ? 'text' : 'password'} value={password} onChange={e => setPassword(e.target.value)} placeholder="Enter your password" autoComplete="current-password" required /><button type="button" onClick={() => setShowPassword(!showPassword)} aria-label="Toggle password visibility">{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></label><label>Authenticator code (if MFA is enabled)<input type="text" inputMode="numeric" autoComplete="one-time-code" value={totpCode} onChange={e => setTotpCode(e.target.value)} placeholder="123456" maxLength={12} /></label>{error && <div className="form-error">{error}</div>}<button className="button button-primary login-submit" disabled={submitting}>{submitting ? 'Signing in…' : 'Continue to dashboard'}<ArrowRight size={17} /></button></form><div className="login-note"><ShieldCheck size={15} /> Protected with server-side authentication</div></div><div className="login-panel-bottom">PERSONAL PORTFOLIO · ADMINISTRATOR AREA <span>© {new Date().getFullYear()}</span></div></div>
  </div>
}
