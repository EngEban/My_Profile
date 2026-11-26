import { useEffect, useMemo, useState } from 'react'
import { Code2 } from 'lucide-react'
import { api, type PageResult, type PublicItem } from '../../api/client'
import { localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'

export default function PublicSkills() {
  const { language } = useSite(); const ar = language === 'ar'
  const [skills, setSkills] = useState<PublicItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useSeo({ title: ar ? 'المهارات' : 'Skills', description: ar ? 'المهارات والتقنيات المصنفة.' : 'Technical skills and technologies grouped by discipline.' })
  const load = async () => {
    setLoading(true); setError('')
    try { const { data } = await api.get<PageResult<PublicItem>>('/public/skills', { params: { page: 1, page_size: 100 } }); setSkills(data.items || []) }
    catch (err) { setError(err instanceof Error ? err.message : 'Unable to load skills') }
    finally { setLoading(false) }
  }
  useEffect(() => { void load() }, [])
  const groups = useMemo(() => skills.reduce<Record<string, PublicItem[]>>((acc, skill) => { const category = String(skill.category || 'Other'); (acc[category] ||= []).push(skill); return acc }, {}), [skills])
  return <div className="public-page public-container collection-page"><div className="public-page-heading"><span className="eyebrow">THE ENGINEERING TOOLKIT</span><h1>{ar ? 'المهارات والتقنيات' : 'Skills & technologies'}<span>.</span></h1><p>{ar ? 'مجالات العمل والأدوات التي أستخدمها في بناء الحلول.' : 'The tools, frameworks and disciplines used to design and build software.'}</p></div>
    {loading ? <div className="home-section-skeleton"><span /><span /><span /></div> : error ? <div className="public-error-panel" role="alert"><p>{error}</p><button className="button button-outline" onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div> : skills.length ? <div className="skill-groups">{Object.entries(groups).map(([category, entries]) => <section key={category}><div className="skill-group-heading"><Code2 size={18} /><h2>{category}</h2><span>{entries.length} {ar ? 'مهارات' : 'skills'}</span></div><div className="skill-full-grid">{entries.map(skill => <div className="skill-full-card" key={skill.id}><div><span className="skill-symbol">{String(skill.icon || '⌘')}</span><strong>{localized(skill as Record<string, unknown>, 'name', language)}</strong></div>{localized(skill as Record<string, unknown>, 'description', language) && <p>{localized(skill as Record<string, unknown>, 'description', language)}</p>}</div>)}</div></section>)}</div> : <div className="public-empty"><strong>{ar ? 'لم تتم إضافة المهارات بعد.' : 'Skills have not been added yet.'}</strong><p>{ar ? 'لا توجد مهارات منشورة للعرض حاليًا.' : 'There are no published skills to display right now.'}</p></div>}
  </div>
}
