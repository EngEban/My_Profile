import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Activity, BookOpen, BriefcaseBusiness, ChevronDown, ExternalLink, FileText, GraduationCap, Images, LayoutDashboard, LogOut, Mail, Menu, Settings, ShieldCheck, UserRound, Wrench, X, Files } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import type { AgentSessionsResponse } from '../api/generated'
import { queryKeys, useApiQuery } from '../api/query'

const sections = [
  { label: 'Workspace', items: [
    { to: '/admin', label: 'Overview', icon: LayoutDashboard, end: true },
    { to: '/admin/profile', label: 'Profile', icon: UserRound },
  ] },
  { label: 'Content', items: [
    { to: '/admin/projects', label: 'Projects', icon: BriefcaseBusiness },
    { to: '/admin/research', label: 'Research', icon: Activity },
    { to: '/admin/articles', label: 'Articles', icon: FileText },
    { to: '/admin/skills', label: 'Skills', icon: Wrench },
    { to: '/admin/experiences', label: 'Experience', icon: BookOpen },
    { to: '/admin/education', label: 'Education', icon: GraduationCap },
    { to: '/admin/certifications', label: 'Certifications', icon: ShieldCheck },
  ] },
  { label: 'Manage', items: [
    { to: '/admin/pages', label: 'Pages', icon: Files },
    { to: '/admin/media', label: 'Media library', icon: Images },
    { to: '/admin/messages', label: 'Messages', icon: Mail },
    { to: '/admin/agent', label: 'Profile agent', icon: Mail },
    { to: '/admin/settings', label: 'Site settings', icon: Settings },
  ] },
]

export default function AdminLayout() {
  const { admin, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const currentLabel = sections.flatMap(s => s.items).find(i => i.end ? location.pathname === i.to : location.pathname.startsWith(i.to))?.label || 'Admin console'
  const [mobileOpen, setMobileOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const agentSessionsQuery = useApiQuery<AgentSessionsResponse>(queryKeys.agentSessionsBadge, '/admin/agent/sessions', { params: { page: 1, page_size: 1 }, staleTime: 10_000, refetchInterval: () => document.visibilityState === 'visible' ? 8000 : false })
  const totalUnread = agentSessionsQuery.data?.total_unread || 0
  const signOut = async () => { await logout(); navigate('/admin/login') }
  useEffect(() => { document.documentElement.lang = 'en'; document.documentElement.dir = 'ltr' }, [])
  useEffect(() => { document.title = `${currentLabel} | Admin` }, [currentLabel])
  return <div className="admin-shell">
    {mobileOpen && <button className="mobile-scrim" aria-label="Close menu" onClick={() => setMobileOpen(false)} />}
    <aside className={`admin-sidebar ${mobileOpen ? 'is-open' : ''}`}>
      <div className="brand-lockup"><div className="brand-mark">P<span>.</span></div><div><strong>PORTFOLIO</strong><small>CONTROL CENTER</small></div><button className="icon-button sidebar-close" aria-label="Close menu" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
      <div className="workspace-label">PERSONAL WORKSPACE</div>
      <nav className="side-nav">
        {sections.map((section) => <div className="nav-section" key={section.label}>
          <div className="nav-section-title">{section.label}</div>
          {section.items.map((item) => <NavLink key={item.to} to={item.to} end={item.end} onClick={() => setMobileOpen(false)} className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}>
            <item.icon size={17} strokeWidth={1.8} /><span>{item.label}</span>{item.to === '/admin/agent' && totalUnread > 0 && <span className="unread-dot" aria-label={`${totalUnread} unread`} title={`${totalUnread} unread`} />}
          </NavLink>)}
        </div>)}
      </nav>
      <div className="sidebar-bottom"><div className="sidebar-tip"><span className="tip-dot" />Your workspace is private<strong>Keep your account secure</strong></div><span className="sidebar-version">PORTFOLIO CMS · v1.0</span></div>
    </aside>
    <main className="admin-main">
      <header className="admin-topbar">
        <button className="icon-button mobile-menu" aria-label="Open menu" onClick={() => setMobileOpen(true)}><Menu size={20} /></button>
        <div className="topbar-breadcrumb"><span>Workspace</span><span className="crumb-slash">/</span><strong>{currentLabel}</strong></div>
        <div className="topbar-actions">
          <a className="topbar-public-link" href="/" target="_blank" rel="noreferrer"><ExternalLink size={15} /> View website</a>
          <div className="topbar-profile-wrap">
            <button className="profile-trigger" onClick={() => setProfileOpen(!profileOpen)}><span className="avatar-mini">{admin?.email?.slice(0, 1).toUpperCase() || 'A'}</span><span className="profile-email">{admin?.email}</span><ChevronDown size={14} /></button>
            {profileOpen && <div className="profile-menu"><div className="profile-menu-email">Signed in as<br /><strong>{admin?.email}</strong></div><button onClick={signOut}><LogOut size={15} /> Sign out</button></div>}
          </div>
        </div>
      </header>
      <div className="admin-content"><Outlet /></div>
    </main>
  </div>
}
