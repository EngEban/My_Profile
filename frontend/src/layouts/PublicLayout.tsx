import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ArrowUpRight, Lock, Menu, Moon, Sun, X } from 'lucide-react'
import { api, safeHref } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Language, SiteContext } from '../site/SiteContext'
import NotFound from '../pages/NotFound'
import AgentChat from '../components/AgentChat'

type ProfileSummary = {
  display_name?: string
  display_name_ar?: string
  professional_title?: string
  professional_title_ar?: string
  bio?: string
  bio_ar?: string
  email?: string
  social_links?: Array<{ url: string; label?: string; platform?: string }>
}
type NavigationPage = { id: number; slug: string; title: string; title_ar?: string; navigation_label?: string; navigation_label_ar?: string; navigation_order?: number }
type SiteSettings = { general?: { website_title?: string; footer_text?: string; default_language?: Language; allow_arabic?: boolean }; seo?: { title?: string; description?: string; canonical_url?: string } }

export default function PublicLayout() {
  const { lang } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const { admin, loading: authLoading } = useAuth()
  const routeLanguage: Language | null = lang === 'ar' || lang === 'en' ? lang : null
  const initialRouteLanguage = useRef(routeLanguage).current
  const [hasSavedLanguagePreference] = useState(() => ['ar', 'en'].includes(localStorage.getItem('portfolio-language') || ''))
  const [storedLanguage, setStoredLanguage] = useState<Language>(() => localStorage.getItem('portfolio-language') === 'ar' ? 'ar' : 'en')
  const [settingsLoaded, setSettingsLoaded] = useState(false)
  const language: Language = routeLanguage || storedLanguage
  const [theme, setTheme] = useState<'light' | 'dark'>(() => localStorage.getItem('portfolio-theme') === 'dark' ? 'dark' : 'light')
  const [profile, setProfile] = useState<ProfileSummary>({})
  const [settings, setSettings] = useState<SiteSettings>({})
  const [customPages, setCustomPages] = useState<NavigationPage[]>([])
  const [menuOpen, setMenuOpen] = useState(false)

  useEffect(() => {
    let active = true
    Promise.allSettled([api.get<ProfileSummary>('/public/profile'), api.get<SiteSettings>('/public/settings'), api.get<{ items: NavigationPage[] }>('/public/pages/navigation')]).then(([profileResult, settingsResult, pagesResult]) => {
      if (!active) return
      if (profileResult.status === 'fulfilled') setProfile(profileResult.value.data)
      if (settingsResult.status === 'fulfilled') {
        const loadedSettings = settingsResult.value.data
        setSettings(loadedSettings)
        if (!initialRouteLanguage && !hasSavedLanguagePreference) {
          const defaultLanguage: Language = loadedSettings.general?.default_language === 'ar' && loadedSettings.general?.allow_arabic !== false ? 'ar' : 'en'
          setStoredLanguage(defaultLanguage)
          localStorage.setItem('portfolio-language', defaultLanguage)
        }
      }
      if (pagesResult.status === 'fulfilled') setCustomPages(pagesResult.value.data.items || [])
      setSettingsLoaded(true)
    })
    return () => { active = false }
  }, [hasSavedLanguagePreference, initialRouteLanguage])

  const pathFor = useCallback((path: string) => {
    const clean = path.startsWith('/') ? path : `/${path}`
    const withoutLanguage = clean.replace(/^\/(ar|en)(?=\/|$)/, '') || '/'
    return `/${language}${withoutLanguage === '/' ? '' : withoutLanguage}`
  }, [language])

  const changeLanguage = useCallback((value: Language) => {
    setStoredLanguage(value)
    localStorage.setItem('portfolio-language', value)
    const nextPath = location.pathname.replace(/^\/(ar|en)(?=\/|$)/, '') || '/'
    navigate(`/${value}${nextPath === '/' ? '' : nextPath}${location.search}`, { replace: false })
    setMenuOpen(false)
  }, [location.pathname, location.search, navigate])

  useEffect(() => {
    if (routeLanguage) {
      setStoredLanguage(routeLanguage)
      localStorage.setItem('portfolio-language', routeLanguage)
      return
    }
    if (!settingsLoaded) return
    const nextPath = pathFor(location.pathname)
    if (location.pathname !== nextPath) navigate(`${nextPath}${location.search}`, { replace: true })
  }, [routeLanguage, location.pathname, location.search, navigate, pathFor, settingsLoaded])

  useEffect(() => {
    document.documentElement.lang = language
    document.documentElement.dir = language === 'ar' ? 'rtl' : 'ltr'
  }, [language])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  const changeTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    localStorage.setItem('portfolio-theme', next)
  }

  const isArabic = language === 'ar'
  const links = useMemo(() => [
    { to: '/', label: isArabic ? 'الرئيسية' : 'Home' },
    { to: '/about', label: isArabic ? 'من أنا' : 'About' },
    { to: '/projects', label: isArabic ? 'المشاريع' : 'Projects' },
    { to: '/research', label: isArabic ? 'الأبحاث' : 'Research' },
    { to: '/blog', label: isArabic ? 'المقالات' : 'Writing' },
    { to: '/skills', label: isArabic ? 'المهارات' : 'Skills' },
  ], [isArabic])
  const dynamicLinks = useMemo(() => customPages.map(page => ({ to: `/pages/${page.slug}`, label: (isArabic ? page.navigation_label_ar : page.navigation_label) || (isArabic ? page.title_ar : page.title) || page.title })), [customPages, isArabic])
  const socials = profile.social_links || []
  const displayName = isArabic ? (profile.display_name_ar || profile.display_name) : profile.display_name
  const siteTitle = settings.general?.website_title || displayName || 'Personal Portfolio'
  if (lang && lang !== 'ar' && lang !== 'en') return <NotFound />

  return <SiteContext.Provider value={{ language, setLanguage: changeLanguage, pathFor, seoDefaults: settings.seo || {}, siteTitle }}>
    <div className={`public-site ${isArabic ? 'rtl' : ''} ${theme === 'dark' ? 'dark-theme' : ''}`} dir={isArabic ? 'rtl' : 'ltr'}>
      <a className="skip-link" href="#main-content">{isArabic ? 'انتقل إلى المحتوى' : 'Skip to content'}</a>
      <header className="public-header"><div className="public-nav-wrap">
        <Link to={pathFor('/')} className="public-brand"><span className="public-brand-mark">{displayName ? displayName.slice(0, 1).toUpperCase() : 'P'}</span><span>{displayName || siteTitle}<small>{(isArabic ? profile.professional_title_ar : profile.professional_title) || 'PERSONAL PORTFOLIO'}</small></span></Link>
        <nav className={`public-nav ${menuOpen ? 'open' : ''}`} aria-label={isArabic ? 'التنقل الرئيسي' : 'Main navigation'}>{[...links, ...dynamicLinks].map(link => <NavLink key={link.to} to={pathFor(link.to)} end={link.to === '/'} onClick={() => setMenuOpen(false)}>{link.label}</NavLink>)}<Link className="nav-contact" to={pathFor('/contact')} onClick={() => setMenuOpen(false)}>{isArabic ? 'تواصل معي' : 'Let’s talk'} <ArrowUpRight size={15} /></Link></nav>
        <div className="public-header-actions">{settings.general?.allow_arabic !== false && <button className="language-toggle" onClick={() => changeLanguage(isArabic ? 'en' : 'ar')} aria-label={isArabic ? 'Switch to English' : 'التبديل إلى العربية'}>{isArabic ? 'EN' : 'عربي'}</button>}<button className="language-toggle theme-toggle" onClick={changeTheme} aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} title={theme === 'dark' ? 'Light mode' : 'Dark mode'}>{theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}</button><button className="public-menu-toggle" onClick={() => setMenuOpen(!menuOpen)} aria-expanded={menuOpen} aria-label={menuOpen ? 'Close menu' : 'Open menu'}>{menuOpen ? <X size={21} /> : <Menu size={21} />}</button></div>
      </div></header>
      <main className="public-main" id="main-content"><Outlet /></main>
      <footer className="public-footer"><div className="public-footer-inner"><div><Link to={pathFor('/')} className="public-brand footer-brand"><span className="public-brand-mark">{displayName ? displayName.slice(0, 1).toUpperCase() : 'P'}</span><span>{displayName || 'Portfolio'}<small>{isArabic ? 'مهندس برمجيات · الذكاء الاصطناعي' : 'SOFTWARE · AI · RESEARCH'}</small></span></Link><p>{(isArabic ? profile.bio_ar : profile.bio) || (isArabic ? 'مساحة لعرض المشاريع والأبحاث والكتابة التقنية.' : 'A space for engineering work, research and technical writing.')}</p></div><div className="footer-links"><span>{isArabic ? 'استكشف' : 'EXPLORE'}</span><Link to={pathFor('/projects')}>{isArabic ? 'المشاريع' : 'Projects'}</Link><Link to={pathFor('/research')}>{isArabic ? 'الأبحاث' : 'Research'}</Link><Link to={pathFor('/blog')}>{isArabic ? 'المقالات' : 'Writing'}</Link>{dynamicLinks.map(link => <Link key={link.to} to={pathFor(link.to)}>{link.label}</Link>)}</div><div className="footer-links"><span>{isArabic ? 'تواصل' : 'CONNECT'}</span>{socials.slice(0, 4).map((social, index) => <a href={safeHref(social.url)} target="_blank" rel="noreferrer" key={index}>{social.label || social.platform || 'Social link'} <ArrowUpRight size={12} /></a>)}{profile.email && <a href={`mailto:${profile.email}`}>{profile.email} <ArrowUpRight size={12} /></a>}{!authLoading && admin && (<Link to="/admin" className="footer-admin-link" title={isArabic ? 'لوحة التحكم' : 'Admin dashboard'} aria-label={isArabic ? 'لوحة التحكم' : 'Admin dashboard'}><Lock size={12} /> {isArabic ? 'لوحة التحكم' : 'Admin'}</Link>)}</div></div><div className="footer-bottom"><span>© {new Date().getFullYear()} {displayName || 'Portfolio'}. {isArabic ? 'جميع الحقوق محفوظة.' : 'All rights reserved.'}</span><span>{settings.general?.footer_text || (isArabic ? 'صُمم بعناية.' : 'Designed with intention.')}</span></div></footer>
      <AgentChat language={language} />
    </div>
  </SiteContext.Provider>
}