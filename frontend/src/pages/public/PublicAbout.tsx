import { useEffect, useState } from 'react'
import { ArrowUpRight, Award, BriefcaseBusiness, Download, GraduationCap } from 'lucide-react'
import { api, mediaUrl, type PageResult, type PublicItem, safeHref } from '../../api/client'
import { localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'

type Profile = { display_name?: string; display_name_ar?: string; professional_title?: string; professional_title_ar?: string; location?: string; location_ar?: string; email?: string; phone?: string; avatar?: string; cv?: string; interests?: string[]; interests_ar?: string[]; social_links?: Array<{ label?: string; platform?: string; url: string }> }

export default function PublicAbout() {
  const { language } = useSite(); const ar = language === 'ar'
  const [profile, setProfile] = useState<Profile>({})
  const [experience, setExperience] = useState<PublicItem[]>([])
  const [education, setEducation] = useState<PublicItem[]>([])
  const [certs, setCerts] = useState<PublicItem[]>([])
  const [errors, setErrors] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  useSeo({ title: ar ? 'من أنا' : 'About', description: localized(profile as Record<string, unknown>, 'about', language) || localized(profile as Record<string, unknown>, 'bio', language) })
  const load = async () => {
    setLoading(true); setErrors([])
    const jobs = [
      api.get<Profile>('/public/profile').then(({ data }) => setProfile(data)),
      api.get<PageResult<PublicItem>>('/public/experiences', { params: { page: 1, page_size: 50 } }).then(({ data }) => setExperience(data.items || [])),
      api.get<PageResult<PublicItem>>('/public/education', { params: { page: 1, page_size: 50 } }).then(({ data }) => setEducation(data.items || [])),
      api.get<PageResult<PublicItem>>('/public/certifications', { params: { page: 1, page_size: 50 } }).then(({ data }) => setCerts(data.items || [])),
    ]
    const results = await Promise.allSettled(jobs)
    setErrors(results.filter(result => result.status === 'rejected').map(result => result.reason instanceof Error ? result.reason.message : 'A section could not be loaded.'))
    setLoading(false)
  }
  useEffect(() => { void load() }, [])
  const interests = ar && profile.interests_ar?.length ? profile.interests_ar : profile.interests || []
  const profileName = localized(profile as Record<string, unknown>, 'display_name', language)
  const title = localized(profile as Record<string, unknown>, 'professional_title', language)
  const about = localized(profile as Record<string, unknown>, 'about', language) || localized(profile as Record<string, unknown>, 'bio', language)
  const hasProfileIntroduction = Boolean(profileName || title || about || profile.avatar || profile.location || profile.location_ar || profile.email || profile.cv)
  return <div className="public-page public-container about-page"><div className="public-page-heading"><span className="eyebrow">THE PERSON BEHIND THE WORK</span><h1>{ar ? 'من أنا' : 'A little about me'}<span>.</span></h1><p>{ar ? 'خلف كل مشروع فكرة ومنهجية ورغبة في التعلم.' : 'Behind every project is a problem worth understanding and a solution worth building.'}</p></div>
    {errors.length > 0 && <div className="public-inline-error" role="alert"><span>{ar ? 'تعذر تحميل بعض أقسام الصفحة.' : 'Some sections could not be loaded.'}</span><button onClick={() => void load()}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div>}
    {hasProfileIntroduction && <section className="about-intro"><div className="about-photo">{profile.avatar ? <img src={mediaUrl(profile.avatar)} alt={profileName || 'Profile portrait'} /> : <div className="about-photo-placeholder">{profileName ? profileName.slice(0, 1).toUpperCase() : ' '}</div>}</div><div><span className="eyebrow">{ar ? 'نبذة مهنية' : 'PROFESSIONAL INTRODUCTION'}</span><h2>{profileName || (ar ? 'نبذة مهنية' : 'Professional profile')}</h2>{title && <h3>{title}</h3>}{about && <p>{about}</p>}<div className="about-contact-line">{localized(profile as Record<string, unknown>, 'location', language) && <span>{localized(profile as Record<string, unknown>, 'location', language)}</span>}{profile.email && <a href={`mailto:${profile.email}`}>{profile.email} <ArrowUpRight size={13} /></a>}{profile.cv && <a href={mediaUrl(profile.cv)} download={`${profileName || 'CV'}.pdf`}><Download size={13} /> {ar ? 'تحميل السيرة الذاتية' : 'Download CV'}</a>}</div></div></section>}
    {interests.length > 0 && <section className="about-section"><span className="eyebrow">TECHNICAL INTERESTS</span><h2>{ar ? 'ما يثير فضولي.' : 'What I am curious about.'}</h2><div className="detail-tags">{interests.map(value => <span key={value}>{value}</span>)}</div></section>}
    {experience.length > 0 && <section className="about-section timeline-section"><div className="section-heading"><div><span className="eyebrow">CAREER JOURNEY</span><h2>{ar ? 'الخبرات المهنية.' : 'Experience.'}</h2></div><BriefcaseBusiness size={20} /></div>{experience.map(item => <div className="timeline-item" key={item.id}><span className="timeline-dot" /><div><div className="timeline-meta">{String(item.start_date || '')} — {item.is_current ? (ar ? 'حتى الآن' : 'Present') : String(item.end_date || '')}</div><h3>{localized(item as Record<string, unknown>, 'role', language)}</h3><strong>{localized(item as Record<string, unknown>, 'organization', language) || String(item.organization || '')}</strong><p>{localized(item as Record<string, unknown>, 'description', language)}</p></div></div>)}</section>}
    {education.length > 0 && <section className="about-section"><div className="section-heading"><div><span className="eyebrow">ACADEMIC BACKGROUND</span><h2>{ar ? 'التعليم.' : 'Education.'}</h2></div><GraduationCap size={20} /></div><div className="about-grid">{education.map(item => <div className="about-info-card" key={item.id}><span>{String(item.start_date || '')} {item.end_date ? `— ${item.end_date}` : ''}</span><h3>{localized(item as Record<string, unknown>, 'institution', language) || String(item.institution || '')}</h3><strong>{localized(item as Record<string, unknown>, 'degree', language)} {localized(item as Record<string, unknown>, 'field_of_study', language) ? `· ${localized(item as Record<string, unknown>, 'field_of_study', language)}` : ''}</strong>{localized(item as Record<string, unknown>, 'description', language) && <p>{localized(item as Record<string, unknown>, 'description', language)}</p>}</div>)}</div></section>}
    {certs.length > 0 && <section className="about-section"><div className="section-heading"><div><span className="eyebrow">CONTINUOUS LEARNING</span><h2>{ar ? 'الشهادات والإنجازات.' : 'Certifications & achievements.'}</h2></div><Award size={20} /></div><div className="cert-list">{certs.map(item => <div key={item.id}><span className="cert-icon"><Award size={16} /></span><div><h3>{localized(item as Record<string, unknown>, 'name', language) || String(item.name || '')}</h3><p>{localized(item as Record<string, unknown>, 'issuer', language) || String(item.issuer || '')}{item.issue_date ? ` · ${String(item.issue_date)}` : ''}</p></div>{typeof item.credential_url === 'string' && item.credential_url.trim().length > 0 && <a href={safeHref(item.credential_url)} target="_blank" rel="noreferrer"><ArrowUpRight size={15} /></a>}</div>)}</div></section>}
    {loading && <div className="home-section-skeleton"><span /><span /><span /></div>}
  </div>
}