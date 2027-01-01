import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ArrowUpRight, Menu, X } from 'lucide-react'
import { safeHref } from '../api/client'
import type { NavigationResponse, ProfileResponse, SettingsResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'
import { Language, SiteContext } from '../site/SiteContext'
import NotFound from '../pages/NotFound'
// Lazy: chat code/CSS load after the page, not in the initial bundle.
const AgentChat = lazy(() => import('../components/AgentChat'))

type ProfileSummary = ProfileResponse
type NavigationPage = NavigationResponse['items'][number] & { id: number; slug: string; title: string; title_ar?: string | null; navigation_label?: string | null; navigation_label_ar?: string | null; navigation_order?: number | null }
type SiteSettings = SettingsResponse

/* Identity particle field: copper/patina motes drifting up (eban-portfolio.html #fx). */
function IdentityParticles() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const size = () => { canvas.width = window.innerWidth; canvas.height = window.innerHeight }
    size()
    window.addEventListener('resize', size)
    const particles = Array.from({ length: 60 }, () => [Math.random(), Math.random(), Math.random() * 1.6 + .4, Math.random() * 7])
    let frame = 0
    const draw = (now = 0) => {
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      for (const p of particles) {
        if (!calm) { p[1] -= .0004; if (p[1] < 0) p[1] = 1 }
        ctx.globalAlpha = .25 + .35 * Math.abs(Math.sin(now / 1400 + p[3]))
        ctx.fillStyle = p[3] > 5.8 ? '#6FB5A2' : '#E2A474'
        ctx.beginPath()
        ctx.arc(p[0] * canvas.width + Math.sin(now / 3000 + p[3]) * 14, p[1] * canvas.height, p[2], 0, 7)
        ctx.fill()
      }
      if (!calm) frame = requestAnimationFrame(draw)
    }
    draw()
    return () => { cancelAnimationFrame(frame); window.removeEventListener('resize', size) }
  }, [])
  return <canvas ref={ref} className="identity-particles" aria-hidden="true" />
}

export default function PublicLayout() {
  const { lang } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const routeLanguage: Language | null = lang === 'ar' || lang === 'en' ? lang : null
  // English is the default; Arabic only from the route or a saved visitor choice.
  const [storedLanguage, setStoredLanguage] = useState<Language>(() => localStorage.getItem('portfolio-language') === 'ar' ? 'ar' : 'en')
  const profileQuery = useApiQuery<ProfileSummary>(queryKeys.publicProfile, '/public/profile')
  const settingsQuery = useApiQuery<SiteSettings>(queryKeys.publicSettings, '/public/settings')
  const navigationQuery = useApiQuery<NavigationResponse>(queryKeys.navigation, '/public/pages/navigation')
  const researchQuery = useApiQuery<{ total?: number }>(queryKeys.publicList('research', { page: 1, page_size: 1 }), '/public/research', { params: { page: 1, page_size: 1 } })
  const hasResearch = (researchQuery.data?.total || 0) > 0
  const profile = profileQuery.data || {}
  const settings = settingsQuery.data || {}
  // allow_arabic=false must block direct /ar URLs, not just hide the toggle.
  // While settings load on an /ar route we wait (below) rather than flash
  // Arabic then redirect; a settings error fails open so the site still works.
  const arabicBlocked = settingsQuery.data?.general?.allow_arabic === false
  const language: Language = arabicBlocked ? 'en' : routeLanguage || storedLanguage
  const customPages = (navigationQuery.data?.items || []) as NavigationPage[]
  const [menuOpen, setMenuOpen] = useState(false)

  const pathFor = useCallback((path: string) => {
    const clean = path.startsWith('/') ? path : `/${path}`
    const withoutLanguage = clean.replace(/^\/(ar|en)(?=\/|$)/, '') || '/'
    return `/${language}${withoutLanguage === '/' ? '' : withoutLanguage}`
  }, [language])

  const changeLanguage = useCallback((value: Language) => {
    if (value === 'ar' && arabicBlocked) return
    setStoredLanguage(value)
    localStorage.setItem('portfolio-language', value)
    const nextPath = location.pathname.replace(/^\/(ar|en)(?=\/|$)/, '') || '/'
    navigate(`/${value}${nextPath === '/' ? '' : nextPath}${location.search}`, { replace: false })
    setMenuOpen(false)
  }, [arabicBlocked, location.pathname, location.search, navigate])

  useEffect(() => {
    if (arabicBlocked && routeLanguage === 'ar') {
      const rest = location.pathname.replace(/^\/ar(?=\/|$)/, '') || ''
      navigate(`/en${rest}${location.search}`, { replace: true })
      return
    }
    if (routeLanguage) {
      setStoredLanguage(routeLanguage)
      localStorage.setItem('portfolio-language', routeLanguage)
      return
    }
    const nextPath = pathFor(location.pathname)
    if (location.pathname !== nextPath) navigate(`${nextPath}${location.search}`, { replace: true })
  }, [arabicBlocked, routeLanguage, location.pathname, location.search, navigate, pathFor])

  useEffect(() => { setMenuOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!menuOpen) return
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenuOpen(false) }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [menuOpen])

  useEffect(() => {
    document.documentElement.lang = language
    document.documentElement.dir = language === 'ar' ? 'rtl' : 'ltr'
  }, [language])

  const isArabic = language === 'ar'
  const links = useMemo(() => [
    { to: '/', label: isArabic ? 'الرئيسية' : 'Home' },
    { to: '/about', label: isArabic ? 'عني' : 'About' },
    { to: '/projects', label: isArabic ? 'المشاريع' : 'Projects' },
    ...(hasResearch ? [{ to: '/research', label: isArabic ? 'الأبحاث' : 'Research' }] : []),
    { to: '/blog', label: isArabic ? 'المدونة' : 'Blog' },
    { to: '/skills', label: isArabic ? 'المهارات' : 'Skills' },
  ] , [isArabic, hasResearch])
  const dynamicLinks = useMemo(() => customPages.map(page => ({ to: `/pages/${page.slug}`, label: (isArabic ? page.navigation_label_ar : page.navigation_label) || (isArabic ? page.title_ar : page.title) || page.title })), [customPages, isArabic])
  const socials = (profile.social_links || []) as Array<{ url: string; label?: string; platform?: string }>
  const displayName = (isArabic ? (profile.display_name_ar || profile.display_name) : profile.display_name) || (isArabic ? 'إيبان طبيل' : 'Eban Tbail')
  const siteTitle = settings.general?.website_title || displayName
  const bio = isArabic ? profile.bio_ar : profile.bio
  const showConnect = socials.length > 0 || Boolean(profile.email)
  if (lang && lang !== 'ar' && lang !== 'en') return <SiteContext.Provider value={{ language: 'en', setLanguage: changeLanguage, pathFor: (path: string) => `/en${path === '/' ? '' : path}`, siteTitle }}>
    <div className="public-site" dir="ltr"><main className="public-main" id="main-content"><NotFound /></main></div>
  </SiteContext.Provider>
  if (routeLanguage === 'ar' && settingsQuery.isPending) return <div className="public-site" dir="ltr"><div className="public-loading" role="status"><span className="spinner" /> Loading…</div></div>

  return <SiteContext.Provider value={{ language, setLanguage: changeLanguage, pathFor, seoDefaults: { title: settings.seo?.title || undefined, description: settings.seo?.description || undefined, canonical_url: settings.seo?.canonical_url || undefined }, siteTitle }}>
    <div className={`public-site ${isArabic ? 'rtl' : ''}`} dir={isArabic ? 'rtl' : 'ltr'}>
      <IdentityParticles />
      <a className="skip-link" href="#main-content">{isArabic ? 'انتقل إلى المحتوى' : 'Skip to content'}</a>
      <header className="public-header"><div className="public-nav-wrap">
        <Link to={pathFor('/')} className="public-brand">{displayName}</Link>
        <nav id="public-nav" className={`public-nav ${menuOpen ? 'open' : ''}`} aria-label={isArabic ? 'التنقل الرئيسي' : 'Main navigation'}>{[...links, ...dynamicLinks].map(link => <NavLink key={link.to} to={pathFor(link.to)} end={link.to === '/'} onClick={() => setMenuOpen(false)}>{link.label}</NavLink>)}<Link className="nav-contact" to={pathFor('/contact')} onClick={() => setMenuOpen(false)}>{isArabic ? 'تواصل' : 'Contact'} <ArrowUpRight size={15} /></Link></nav>
        <div className="public-header-actions">{settings.general?.allow_arabic !== false && <button className="language-toggle" onClick={() => changeLanguage(isArabic ? 'en' : 'ar')} aria-label={isArabic ? 'Switch to English' : 'التبديل إلى العربية'}>{isArabic ? 'English' : 'العربية'}</button>}<button className="public-menu-toggle" onClick={() => setMenuOpen(!menuOpen)} aria-expanded={menuOpen} aria-controls="public-nav" aria-label={menuOpen ? (isArabic ? 'إغلاق القائمة' : 'Close menu') : (isArabic ? 'فتح القائمة' : 'Open menu')}>{menuOpen ? <X size={21} /> : <Menu size={21} />}</button></div>
      </div></header>
      <main className="public-main" id="main-content" aria-busy={profileQuery.isFetching || settingsQuery.isFetching}>
        {(profileQuery.isError || settingsQuery.isError) && <div className="public-container"><div className="public-inline-error" role="alert"><span>{isArabic ? 'تعذر تحميل بعض بيانات الموقع؛ قد تظهر معلومات ناقصة.' : 'Some site information could not be loaded; details may be incomplete.'}</span><button type="button" onClick={() => { void profileQuery.refetch(); void settingsQuery.refetch() }}>{isArabic ? 'إعادة المحاولة' : 'Retry'}</button></div></div>}
        <Outlet /></main>
      <footer className="public-footer"><div className="public-footer-inner"><div><Link to={pathFor('/')} className="public-brand footer-brand">{displayName}</Link>{bio && <p>{bio}</p>}</div><div className="footer-links"><span>{isArabic ? 'استكشف' : 'EXPLORE'}</span><Link to={pathFor('/projects')}>{isArabic ? 'المشاريع' : 'Projects'}</Link>{hasResearch && <Link to={pathFor('/research')}>{isArabic ? 'الأبحاث' : 'Research'}</Link>}<Link to={pathFor('/blog')}>{isArabic ? 'المدونة' : 'Blog'}</Link>{dynamicLinks.map(link => <Link key={link.to} to={pathFor(link.to)}>{link.label}</Link>)}</div>{showConnect && <div className="footer-links"><span>{isArabic ? 'تواصل' : 'CONNECT'}</span>{socials.slice(0, 4).map((social, index) => <a href={safeHref(social.url)} target="_blank" rel="noreferrer" key={index}>{social.label || social.platform || 'Social link'} <ArrowUpRight size={12} /></a>)}{profile.email && <a href={`mailto:${profile.email}`}>{isArabic ? 'البريد الإلكتروني' : 'Email'} <ArrowUpRight size={12} /></a>}</div>}</div><div className="footer-bottom"><span>© {new Date().getFullYear()} · {displayName}</span>{settings.general?.footer_text && !(isArabic && !/[\u0600-\u06FF]/.test(settings.general.footer_text)) && <span>{settings.general.footer_text}</span>}</div></footer>
      <Suspense fallback={null}><AgentChat language={language} /></Suspense>
    </div>
  </SiteContext.Provider>
}
