import { useCallback, useEffect, useState } from 'react'
import { Activity, ArrowUpRight, BookOpen, BriefcaseBusiness, CheckCircle2, Circle, FileText, Images, Mail, Plus, RefreshCw, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'

type ProfileCheck = { key: string; label: string; complete: boolean }
type DashboardData = {
  counts: Record<string, number>
  profile_completion?: { completed: number; total: number; percentage: number; checks: ProfileCheck[] }
  recent_activities: Array<{ id: number; description: string; action: string; created_at: string }>
  recent_projects: Array<{ id: number; title: string; category?: string; status: string; created_at: string }>
  recent_articles: Array<{ id: number; title: string; status: string; created_at: string }>
}
const metricConfig = [
  { key: 'projects', label: 'Total projects', icon: BriefcaseBusiness, tint: 'blue', sub: 'All project entries' },
  { key: 'articles', label: 'Articles', icon: FileText, tint: 'violet', sub: 'Published & drafts' },
  { key: 'research', label: 'Research items', icon: Activity, tint: 'teal', sub: 'Research library' },
  { key: 'pages', label: 'Custom pages', icon: FileText, tint: 'blue', sub: 'Website pages' },
  { key: 'unread_messages', label: 'Unread messages', icon: Mail, tint: 'amber', sub: 'Awaiting your review' },
]

export default function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const load = useCallback(async () => {
    setLoading(true); setError('')
    try { const response = await api.get<DashboardData>('/admin/dashboard'); setData(response.data) }
    catch (err) { setError(err instanceof Error ? err.message : 'Unable to load dashboard data.') }
    finally { setLoading(false) }
  }, [])
  useEffect(() => { void load() }, [load])
  const completion = data?.profile_completion
  return <div className="page-stack">
    <div className="page-heading dashboard-heading"><div><span className="eyebrow">OVERVIEW</span><h1>Good to have you back.</h1><p>Live content and profile readiness from your database.</p></div><Link to="/admin/projects" className="button button-primary"><Plus size={17} /> Add a project</Link></div>
    {error && <div className="alert alert-error" role="alert"><span>{error}</span><button className="button button-secondary" onClick={() => void load()}><RefreshCw size={14} /> Retry</button></div>}
    <div className="metric-grid">{metricConfig.map(metric => <div className="metric-card" key={metric.key}><div className={`metric-icon ${metric.tint}`}><metric.icon size={18} /></div><div className="metric-label">{metric.label}</div><div className="metric-value">{loading ? <span className="skeleton-inline" /> : data?.counts[metric.key] ?? 0}</div><div className="metric-foot">{metric.sub}</div></div>)}</div>
    <section className="panel profile-completion-panel"><div className="panel-heading"><div><span className="eyebrow">PROFILE READINESS</span><h2>Make the first impression complete</h2><p className="profile-completion-intro">This indicator is calculated from actual profile, media and published project data.</p></div><div className="completion-score">{loading ? '—' : `${completion?.percentage ?? 0}%`}</div></div><div className="completion-progress"><span style={{ width: `${completion?.percentage ?? 0}%` }} /></div><div className="completion-summary">{completion ? `${completion.completed} of ${completion.total} checks complete` : loading ? 'Checking profile data…' : 'Profile checks are not available.'}<Link to="/admin/profile" className="text-link">Complete profile <ArrowUpRight size={14} /></Link></div>{completion?.checks?.length ? <div className="completion-checks">{completion.checks.map(check => <div className={`completion-check ${check.complete ? 'is-complete' : ''}`} key={check.key}>{check.complete ? <CheckCircle2 size={16} /> : <Circle size={16} />}<span>{check.label}</span></div>)}</div> : null}</section>
    <div className="dashboard-columns">
      <section className="panel dashboard-panel"><div className="panel-heading"><div><span className="eyebrow">CONTENT SNAPSHOT</span><h2>Publishing at a glance</h2></div><span className="panel-icon"><Sparkles size={17} /></span></div><div className="snapshot-row"><div><span className="snapshot-name">Projects published</span><span className="snapshot-caption">Visible on your website</span></div><strong>{data?.counts.published_projects ?? '—'} <small>/ {data?.counts.projects ?? '—'}</small></strong></div><div className="snapshot-track"><span style={{ width: `${data && data.counts.projects ? data.counts.published_projects / data.counts.projects * 100 : 0}%` }} /></div><div className="snapshot-row"><div><span className="snapshot-name">Articles published</span><span className="snapshot-caption">Available in your blog</span></div><strong>{data?.counts.published_articles ?? '—'} <small>/ {data?.counts.articles ?? '—'}</small></strong></div><div className="snapshot-track purple"><span style={{ width: `${data && data.counts.articles ? data.counts.published_articles / data.counts.articles * 100 : 0}%` }} /></div><div className="snapshot-foot"><span><span className="live-dot" /> Live database figures</span><span>{data?.counts.media ?? 0} media files</span></div></section>
      <section className="panel quick-panel"><div className="panel-heading"><div><span className="eyebrow">SHORTCUTS</span><h2>Quick actions</h2></div></div><div className="quick-actions"><Link to="/admin/projects"><span className="quick-icon blue"><BriefcaseBusiness size={17} /></span><span><strong>New project</strong><small>Add work to your portfolio</small></span><ArrowUpRight size={16} /></Link><Link to="/admin/articles"><span className="quick-icon violet"><FileText size={17} /></span><span><strong>Write an article</strong><small>Share a technical insight</small></span><ArrowUpRight size={16} /></Link><Link to="/admin/research"><span className="quick-icon teal"><BookOpen size={17} /></span><span><strong>Add research</strong><small>Document your findings</small></span><ArrowUpRight size={16} /></Link><Link to="/admin/media"><span className="quick-icon amber"><Images size={17} /></span><span><strong>Upload media</strong><small>Manage images and PDFs</small></span><ArrowUpRight size={16} /></Link><Link to="/admin/pages"><span className="quick-icon blue"><FileText size={17} /></span><span><strong>Create a page</strong><small>Build a custom website page</small></span><ArrowUpRight size={16} /></Link></div></section>
    </div>
    <div className="dashboard-columns lower-columns"><section className="panel"><div className="panel-heading"><div><span className="eyebrow">LATEST CONTENT</span><h2>Recently added projects</h2></div><Link className="text-link" to="/admin/projects">Manage all <ArrowUpRight size={14} /></Link></div>{data?.recent_projects.length ? <div className="recent-list">{data.recent_projects.map(item => <div className="recent-item" key={item.id}><div className="recent-file-icon"><BriefcaseBusiness size={16} /></div><div className="recent-item-info"><strong>{item.title}</strong><small>{item.category || 'Project'} · {new Date(item.created_at).toLocaleDateString()}</small></div><span className={`status-pill ${item.status}`}>{item.status}</span></div>)}</div> : <div className="empty-state compact"><div className="empty-icon"><BriefcaseBusiness size={20} /></div><strong>No projects yet</strong><span>Your newly added projects will appear here.</span><Link to="/admin/projects" className="text-link">Create your first project <ArrowUpRight size={14} /></Link></div>}</section>
      <section className="panel"><div className="panel-heading"><div><span className="eyebrow">ACTIVITY</span><h2>Recent activity</h2></div><Activity size={17} className="muted-icon" /></div>{data?.recent_activities.length ? <div className="activity-list">{data.recent_activities.map(item => <div className="activity-item" key={item.id}><span className="activity-dot" /><div><strong>{item.description}</strong><small>{item.action} · {new Date(item.created_at).toLocaleString()}</small></div></div>)}</div> : <div className="empty-state compact"><span>No activity recorded yet.</span><small>Changes in your workspace will show here.</small></div>}</section></div>
  </div>
}
