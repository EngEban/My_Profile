import { ArrowUpRight, Award, BriefcaseBusiness, Download, GraduationCap } from 'lucide-react'
import { mediaUrl, type PublicItem, safeHref } from '../../api/client'
import type { ProfileResponse, PublicPageResponse } from '../../api/generated'
import { queryKeys, useApiQuery } from '../../api/query'
import { formatDate, localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'
import portrait from '../../assets/identity/portrait.webp'
import aboutBanner from '../../assets/identity/about-banner.webp'

type Profile = ProfileResponse

export default function PublicAbout() {
  const { language } = useSite(); const ar = language === 'ar'
  const profileQuery = useApiQuery<Profile>(queryKeys.publicProfile, '/public/profile')
  const experienceQuery = useApiQuery<PublicPageResponse>(queryKeys.publicList('experiences', { page: 1, page_size: 100 }), '/public/experiences', { params: { page: 1, page_size: 100 } })
  const educationQuery = useApiQuery<PublicPageResponse>(queryKeys.publicList('education', { page: 1, page_size: 100 }), '/public/education', { params: { page: 1, page_size: 100 } })
  const certsQuery = useApiQuery<PublicPageResponse>(queryKeys.publicList('certifications', { page: 1, page_size: 100 }), '/public/certifications', { params: { page: 1, page_size: 100 } })
  const profile = profileQuery.data || {}
  const experience = (experienceQuery.data?.items || []) as PublicItem[]
  const education = (educationQuery.data?.items || []) as PublicItem[]
  const certs = (certsQuery.data?.items || []) as PublicItem[]
  const queries = [profileQuery, experienceQuery, educationQuery, certsQuery]
  const errors = queries.flatMap(query => query.error ? [query.error.message] : [])
  const loading = queries.some(query => query.isPending)
  const load = () => Promise.all(queries.map(query => query.refetch()))
  useSeo({ title: ar ? 'من أنا' : 'About', description: localized(profile as Record<string, unknown>, 'about', language) || localized(profile as Record<string, unknown>, 'bio', language) })
  const interests = ar && profile.interests_ar?.length ? profile.interests_ar : profile.interests || []
  const profileName = localized(profile as Record<string, unknown>, 'display_name', language)
  const title = localized(profile as Record<string, unknown>, 'professional_title', language)
  const about = localized(profile as Record<string, unknown>, 'about', language) || localized(profile as Record<string, unknown>, 'bio', language)
  const truncated = [experienceQuery, educationQuery, certsQuery].some(query => (query.data?.total || 0) > (query.data?.items?.length || 0))
  const hasProfileIntroduction = Boolean(profileName || title || about || profile.avatar || profile.location || profile.location_ar || profile.email || profile.cv)
  return <div className="public-page public-container about-page"><div className="public-page-heading"><h1>{ar ? 'عني' : 'About me'}</h1></div><div className="about-banner"><img src={aboutBanner} alt="" width={1920} height={823} fetchPriority="high" decoding="async" /></div>
    {errors.length > 0 && <div className="public-inline-error" role="alert"><span>{ar ? 'تعذر تحميل بعض أقسام الصفحة.' : 'Some sections could not be loaded.'}</span><button onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div>}
    {hasProfileIntroduction && <section className="about-intro"><div className="about-photo"><img src={profile.avatar ? mediaUrl(profile.avatar) : portrait} alt={profileName || (ar ? 'إيبان طبيل' : 'Eban Tbail')} width={900} height={1125} loading="lazy" decoding="async" /></div><div><h2>{profileName || (ar ? 'نبذة مهنية' : 'Professional profile')}</h2>{title && <h3>{title}</h3>}{about && <p>{about}</p>}<div className="about-contact-line">{localized(profile as Record<string, unknown>, 'location', language) && <span>{localized(profile as Record<string, unknown>, 'location', language)}</span>}{profile.email && <a href={`mailto:${profile.email}`}>{ar ? 'البريد الإلكتروني' : 'Email'} <ArrowUpRight size={13} /></a>}{profile.cv && <a href={mediaUrl(profile.cv)} download={`${profileName || 'CV'}.pdf`}><Download size={13} /> {ar ? 'تحميل السيرة الذاتية' : 'Download CV'}</a>}</div></div></section>}
    {interests.length > 0 && <section className="about-section"><h2>{ar ? 'اهتماماتي' : 'Interests'}</h2><div className="detail-tags">{interests.map(value => <span key={value}>{value}</span>)}</div></section>}
    {experience.length > 0 && <section className="about-section timeline-section"><div className="section-heading"><div><h2>{ar ? 'الخبرة' : 'Experience'}</h2></div><BriefcaseBusiness size={20} /></div>{experience.map(item => <div className="timeline-item" key={item.id}><span className="timeline-dot" /><div><div className="timeline-meta">{formatDate(String(item.start_date || ''), language)} — {item.is_current ? (ar ? 'حتى الآن' : 'Present') : formatDate(String(item.end_date || ''), language)}</div><h3>{localized(item as Record<string, unknown>, 'role', language)}</h3><strong>{localized(item as Record<string, unknown>, 'organization', language) || String(item.organization || '')}</strong><p>{localized(item as Record<string, unknown>, 'description', language)}</p></div></div>)}</section>}
    {education.length > 0 && <section className="about-section"><div className="section-heading"><div><h2>{ar ? 'التعليم' : 'Education'}</h2></div><GraduationCap size={20} /></div><div className="about-grid">{education.map(item => <div className="about-info-card" key={item.id}><span>{formatDate(String(item.start_date || ''), language)} {item.end_date ? `— ${formatDate(String(item.end_date), language)}` : ''}</span><h3>{localized(item as Record<string, unknown>, 'institution', language) || String(item.institution || '')}</h3><strong>{localized(item as Record<string, unknown>, 'degree', language)} {localized(item as Record<string, unknown>, 'field_of_study', language) ? `· ${localized(item as Record<string, unknown>, 'field_of_study', language)}` : ''}</strong>{localized(item as Record<string, unknown>, 'description', language) && <p>{localized(item as Record<string, unknown>, 'description', language)}</p>}</div>)}</div></section>}
    {certs.length > 0 && <section className="about-section"><div className="section-heading"><div><h2>{ar ? 'الشهادات' : 'Certifications'}</h2></div><Award size={20} /></div><div className="cert-list">{certs.map(item => <div key={item.id}><span className="cert-icon"><Award size={16} /></span><div><h3>{localized(item as Record<string, unknown>, 'name', language) || String(item.name || '')}</h3><p>{localized(item as Record<string, unknown>, 'issuer', language) || String(item.issuer || '')}{item.issue_date ? ` · ${formatDate(String(item.issue_date), language)}` : ''}</p></div>{typeof item.credential_url === 'string' && item.credential_url.trim().length > 0 && <a href={safeHref(item.credential_url)} target="_blank" rel="noreferrer" aria-label={`${ar ? 'عرض شهادة' : 'View credential'}: ${localized(item as Record<string, unknown>, 'name', language) || String(item.name || '')}`}><ArrowUpRight size={15} /></a>}</div>)}</div></section>}
    {truncated && <p className="muted">{ar ? 'يُعرض أحدث ١٠٠ عنصر في كل قسم.' : 'Showing the first 100 entries in each section.'}</p>}
    {loading && <div className="home-section-skeleton" aria-busy="true"><span /><span /><span /></div>}
  </div>
}