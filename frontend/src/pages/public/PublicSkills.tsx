import { useMemo } from 'react'
import { Code2 } from 'lucide-react'
import { type PublicItem } from '../../api/client'
import type { PublicPageResponse } from '../../api/generated'
import { queryKeys, useApiQuery } from '../../api/query'
import { localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'

const CATEGORY_AR: Record<string, string> = {
  'Programming Languages': 'لغات البرمجة', Frontend: 'الواجهات الأمامية', Backend: 'الواجهات الخلفية',
  Databases: 'قواعد البيانات', 'AI & Machine Learning': 'الذكاء الاصطناعي وتعلم الآلة',
  Frameworks: 'أطر العمل', 'DevOps & Tools': 'DevOps والأدوات',
  'Software Engineering': 'هندسة البرمجيات', Other: 'أخرى',
}
function skillCountAr(n: number): string {
  if (n === 1) return 'مهارة واحدة'
  if (n === 2) return 'مهارتان'
  if (n >= 3 && n <= 10) return `${n} مهارات`
  return `${n} مهارة`
}

export default function PublicSkills() {
  const { language } = useSite(); const ar = language === 'ar'
  const skillsQuery = useApiQuery<PublicPageResponse>(queryKeys.publicList('skills', { page: 1, page_size: 100 }), '/public/skills', { params: { page: 1, page_size: 100 } })
  const skills = (skillsQuery.data?.items || []) as PublicItem[]
  const loading = skillsQuery.isPending
  const error = skillsQuery.error?.message || ''
  const load = () => skillsQuery.refetch()
  useSeo({ title: ar ? 'المهارات' : 'Skills', description: ar ? 'المهارات والتقنيات المصنفة.' : 'Technical skills and technologies grouped by discipline.' })
  const groups = useMemo(() => skills.reduce<Record<string, PublicItem[]>>((acc, skill) => { const category = String(skill.category || 'Other'); (acc[category] ||= []).push(skill); return acc }, {}), [skills])
  return <div className="public-page public-container collection-page" aria-busy={skillsQuery.isFetching}><div className="public-page-heading"><h1>{ar ? 'المهارات' : 'Skills'}</h1></div>
    {loading ? <div className="home-section-skeleton"><span /><span /><span /></div> : error ? <div className="public-error-panel" role="alert"><p>{error}</p><button className="button button-outline" onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div> : skills.length ? <>{(skillsQuery.data?.total || 0) > skills.length && <p className="muted">{ar ? `يُعرض ${skills.length} من ${skillsQuery.data?.total} مهارة.` : `Showing ${skills.length} of ${skillsQuery.data?.total} skills.`}</p>}<div className="skill-groups">{Object.entries(groups).map(([category, entries]) => <section key={category}><div className="skill-group-heading"><Code2 size={18} /><h2>{ar ? (CATEGORY_AR[category] || category) : category}</h2><span>{ar ? skillCountAr(entries.length) : `${entries.length} skills`}</span></div><div className="skill-full-grid">{entries.map(skill => <div className="skill-full-card" key={skill.id}><div><span className="skill-symbol">{String(skill.icon || '⌘')}</span><strong>{localized(skill as Record<string, unknown>, 'name', language)}</strong></div>{localized(skill as Record<string, unknown>, 'description', language) && <p>{localized(skill as Record<string, unknown>, 'description', language)}</p>}</div>)}</div></section>)}</div></> : <div className="public-empty"><strong>{ar ? 'لم تتم إضافة المهارات بعد.' : 'Skills have not been added yet.'}</strong><p>{ar ? 'لا توجد مهارات منشورة للعرض حاليًا.' : 'There are no published skills to display right now.'}</p></div>}
  </div>
}
