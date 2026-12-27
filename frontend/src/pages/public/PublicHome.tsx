import { useCallback, useEffect, useState } from 'react'
import { ArrowRight, ArrowUpRight, BrainCircuit, Braces, Code2, Database, Download, ExternalLink, GraduationCap } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, mediaUrl, type PublicItem, safeHref } from '../../api/client'
import { localized, useSite } from '../../site/SiteContext'
import { useSeo } from '../../hooks/useSeo'

type Profile = {
  display_name?: string; display_name_ar?: string; professional_title?: string; professional_title_ar?: string
  headline?: string; headline_ar?: string; bio?: string; bio_ar?: string; about?: string; about_ar?: string
  email?: string; avatar?: string; cv?: string; social_links?: Array<{ label?: string; platform?: string; url: string }>
  homepage_sections?: Record<string, boolean>
}
type Experience = { id: number; role?: string; role_ar?: string; organization?: string; organization_ar?: string; location?: string; location_ar?: string; start_date?: string; end_date?: string; is_current?: boolean }
type Education = { id: number; institution?: string; institution_ar?: string; degree?: string; degree_ar?: string; field_of_study?: string; field_of_study_ar?: string; start_date?: string; end_date?: string }

function SectionFeedback({ loading, error, onRetry, emptyText, ar }: { loading: boolean; error?: string; onRetry: () => void; emptyText: string; ar: boolean }) {
  if (loading) return <div className="home-section-skeleton" role="status"><span /><span /><span /></div>
  if (error) return <div className="public-inline-error" role="alert"><span>{ar ? 'تعذر تحميل هذا القسم.' : 'This section could not be loaded.'}</span><button type="button" onClick={onRetry}>{ar ? 'إعادة المحاولة' : 'Retry'}</button></div>
  return <div className="public-empty compact-empty">{emptyText}</div>
}

export default function PublicHome() {
  const { language, pathFor } = useSite()
  const ar = language === 'ar'
  const [profile, setProfile] = useState<Profile>({})
  const [projects, setProjects] = useState<PublicItem[]>([])
  const [research, setResearch] = useState<PublicItem[]>([])
  const [articles, setArticles] = useState<PublicItem[]>([])
  const [skills, setSkills] = useState<PublicItem[]>([])
  const [experience, setExperience] = useState<Experience[]>([])
  const [education, setEducation] = useState<Education[]>([])
  const [loading, setLoading] = useState<Record<string, boolean>>({ profile: true, projects: true, research: true, articles: true, skills: true, experience: true, education: true })
  const [errors, setErrors] = useState<Record<string, string>>({})

  useSeo({
    title: ar ? 'الرئيسية' : 'Home',
    description: (ar ? profile.bio_ar : profile.bio) || (ar ? 'معرض أعمال هندسي للمشاريع والأنظمة الذكية والأبحاث التقنية.' : 'Software engineering projects, practical AI systems and technical research.'),
    image: profile.avatar || undefined,
    structuredData: profile.display_name ? {
      '@context': 'https://schema.org', '@type': 'Person',
      name: ar ? profile.display_name_ar || profile.display_name : profile.display_name,
      jobTitle: ar ? profile.professional_title_ar || profile.professional_title : profile.professional_title,
      description: ar ? profile.bio_ar || profile.bio : profile.bio,
      image: profile.avatar ? mediaUrl(profile.avatar) : undefined,
      email: profile.email || undefined,
      sameAs: (profile.social_links || []).map(link => link.url).filter(Boolean),
    } : null,
  })

  const load = useCallback(async <T,>(key: string, endpoint: string, setter: (value: T) => void, params?: Record<string, unknown>, extractItems = false) => {
    setLoading(current => ({ ...current, [key]: true }))
    setErrors(current => ({ ...current, [key]: '' }))
    try {
      const response = await api.get<unknown>(endpoint, { params })
      const data = response.data
      if (extractItems) {
        if (!data || typeof data !== 'object' || !('items' in data) || !Array.isArray(data.items)) throw new Error('The server returned an invalid content response.')
        setter(data.items as T)
      } else {
        setter(data as T)
      }
    } catch (error) {
      setErrors(current => ({ ...current, [key]: error instanceof Error ? error.message : 'Request failed' }))
    } finally {
      setLoading(current => ({ ...current, [key]: false }))
    }
  }, [])

  const loadAll = useCallback(() => {
    void load<Profile>('profile', '/public/profile', setProfile)
    void load<PublicItem[]>('projects', '/public/projects', setProjects, { featured: true, page: 1, page_size: 3 }, true)
    void load<PublicItem[]>('research', '/public/research', setResearch, { featured: true, page: 1, page_size: 2 }, true)
    void load<PublicItem[]>('articles', '/public/articles', setArticles, { page: 1, page_size: 2 }, true)
    void load<PublicItem[]>('skills', '/public/skills', setSkills, { page: 1, page_size: 8 }, true)
    void load<Experience[]>('experience', '/public/experiences', setExperience, { page: 1, page_size: 2 }, true)
    void load<Education[]>('education', '/public/education', setEducation, { page: 1, page_size: 2 }, true)
  }, [load])
  useEffect(() => { loadAll() }, [loadAll])

  const visible = (key: string) => profile.homepage_sections?.[key] !== false
  const profileName = (ar ? profile.display_name_ar : profile.display_name) || profile.display_name || ''
  const headline = localized(profile as Record<string, unknown>, 'headline', language)
  const bio = localized(profile as Record<string, unknown>, 'bio', language)
  const about = localized(profile as Record<string, unknown>, 'about', language) || bio
  const socials = profile.social_links || []

  return <div className="public-page home-page">
    <section className="hero-section public-container">
      <div className="hero-copy">
        <div className="hero-kicker"><span className="hero-kicker-dot" /> {ar ? 'هندسة البرمجيات · الأنظمة الذكية · البحث التقني' : 'SOFTWARE ENGINEERING · APPLIED AI · RESEARCH'}</div>
        <h1>{headline || (ar ? 'أبني برمجيات مدروسة وأنظمة ذكاء اصطناعي عملية.' : 'I build thoughtful software and practical AI systems.')}</h1>
        <p className="hero-bio">{bio || (ar ? 'هندسة البرمجيات والأنظمة الخلفية والذكاء الاصطناعي التطبيقي، من خلال مشاريع وأبحاث تقنية.' : 'Software engineering, backend systems and applied AI, explored through practical projects and technical research.')}</p>
        <div className="hero-actions">
          <Link to={pathFor('/projects')} className="button button-dark">{ar ? 'استكشف المشاريع' : 'Explore projects'} <ArrowUpRight size={17} /></Link>
          <Link to={pathFor('/contact')} className="button button-outline">{ar ? 'تواصل معي' : 'Contact me'} <ArrowRight size={16} /></Link>
          {profile.cv && (
            <a href={mediaUrl(profile.cv)} download={`${profileName || 'CV'}.pdf`} className="button button-outline">
              {ar ? 'تحميل السيرة الذاتية' : 'Download CV'} <Download size={16} />
            </a>
          )}
        </div>
        <div className="hero-socials">{socials.slice(0, 3).map((social, index) => <a key={`${social.url}-${index}`} href={safeHref(social.url)} target="_blank" rel="noreferrer">{social.label || social.platform || social.url} <ExternalLink size={12} /></a>)}{profile.email && <a href={`mailto:${profile.email}`}>{profile.email} <ArrowUpRight size={13} /></a>}</div>
      </div>
      <div className="hero-visual" aria-label={ar ? 'رسم توضيحي لهندسة البرمجيات والذكاء الاصطناعي' : 'Software engineering and AI illustration'}>
        <div className="hero-visual-grid" />
        <div className="hero-orbit hero-orbit-a" /><div className="hero-orbit hero-orbit-b" /><div className="hero-orbit hero-orbit-c" />
        {profile.avatar ? <div className="hero-profile-frame"><img src={mediaUrl(profile.avatar)} alt={profileName || (ar ? 'الصورة الشخصية' : 'Profile portrait')} /></div> : <div className="hero-system-window"><div className="system-window-top"><span /><span /><span /><small>system_overview</small></div><div className="system-window-body"><div className="system-window-icon"><Code2 size={30} /></div><strong>{ar ? 'هندسة برمجيات' : 'Software Engineering'}</strong><span>{ar ? 'من الفكرة إلى المنتج' : 'From idea to product'}</span><div className="system-window-bars"><i /><i /><i /></div></div></div>}
        <div className="floating-chip chip-ai"><BrainCircuit size={15} /> AI / ML</div><div className="floating-chip chip-api"><Braces size={15} /> API DESIGN</div><div className="floating-chip chip-build"><Database size={15} /> DATA SYSTEMS</div>
      </div>
    </section>

    {visible('projects') && <section className="public-section public-container">
      <div className="section-heading"><div><span className="eyebrow">{ar ? 'أعمال مختارة' : 'SELECTED WORK'}</span><h2>{ar ? 'مشاريع تثبت القدرة.' : 'Work that demonstrates capability.'}</h2><p>{ar ? 'أمثلة عملية على حلول وأنظمة تم بناؤها.' : 'Real applications and systems, presented with context and evidence.'}</p></div><Link to={pathFor('/projects')} className="section-link">{ar ? 'كل المشاريع' : 'All projects'} <ArrowUpRight size={16} /></Link></div>
      {projects.length ? <div className="public-card-grid">{projects.map(item => <Link to={pathFor(`/projects/${encodeURIComponent(item.slug)}`)} className="project-card" key={item.id}><div className="project-card-visual">{item.cover_media ? <img src={mediaUrl(String(item.cover_media))} srcSet={String(item.cover_media_srcset || '') || undefined} sizes="(max-width: 720px) 100vw, 480px" alt={String(item.cover_media_alt || localized(item, 'title', language))} loading="lazy" decoding="async" /> : <div className="project-placeholder"><Code2 size={34} /><span>{ar ? 'دراسة حالة هندسية' : 'ENGINEERING CASE STUDY'}</span></div>}<span className="card-open"><ArrowUpRight size={17} /></span></div><div className="project-card-info"><div className="project-meta"><span>{item.category || 'Software'}</span><span>{String(item.project_status || '')}</span></div><h3>{localized(item, 'title', language)}</h3><p>{localized(item, 'excerpt', language) || localized(item, 'description', language).slice(0, 130)}</p><div className="tech-row">{(item.technologies || []).slice(0, 4).map(tech => <span key={tech}>{tech}</span>)}</div></div></Link>)}</div> : <SectionFeedback loading={loading.projects} error={errors.projects} onRetry={() => void load<PublicItem[]>('projects', '/public/projects', setProjects, { featured: true, page: 1, page_size: 3 }, true)} emptyText={ar ? 'لا توجد مشاريع مميزة منشورة بعد.' : 'No featured projects have been published yet.'} ar={ar} />}
    </section>}

    {visible('about') && (about || experience.length > 0 || education.length > 0 || loading.experience || loading.education || errors.experience || errors.education) && <section className="public-section home-about-band"><div className="public-container home-about-layout"><div><span className="eyebrow">{ar ? 'نبذة مهنية' : 'ABOUT THE ENGINEER'}</span><h2>{ar ? 'المنهجية قبل الأدوات.' : 'Thoughtful engineering, beyond the tools.'}</h2>{about && <p>{about}</p>}<Link to={pathFor('/about')} className="section-link">{ar ? 'المزيد عني' : 'More about me'} <ArrowUpRight size={16} /></Link></div><div className="home-about-facts">{experience.map(item => <div className="home-experience-item" key={`experience-${item.id}`}><span className="home-experience-icon"><Code2 size={18} /></span><div><strong>{localized(item as Record<string, unknown>, 'role', language)}</strong><small>{localized(item as Record<string, unknown>, 'organization', language)}{(localized(item as Record<string, unknown>, 'location', language)) ? ` · ${localized(item as Record<string, unknown>, 'location', language)}` : ''}{item.start_date ? ` · ${item.start_date}` : ''}{item.is_current ? ` · ${ar ? 'حتى الآن' : 'Present'}` : ''}</small></div></div>)}{education.map(item => <div className="home-experience-item" key={`education-${item.id}`}><span className="home-experience-icon"><GraduationCap size={18} /></span><div><strong>{localized(item as Record<string, unknown>, 'degree', language) || localized(item as Record<string, unknown>, 'institution', language) || ''}</strong><small>{localized(item as Record<string, unknown>, 'institution', language)}{localized(item as Record<string, unknown>, 'field_of_study', language) ? ` · ${localized(item as Record<string, unknown>, 'field_of_study', language)}` : ''}{item.end_date ? ` · ${item.end_date}` : ''}</small></div></div>)}{(errors.experience || errors.education) && <SectionFeedback loading={loading.experience || loading.education} error={errors.experience || errors.education} onRetry={() => { void load<Experience[]>('experience', '/public/experiences', setExperience, { page: 1, page_size: 2 }, true); void load<Education[]>('education', '/public/education', setEducation, { page: 1, page_size: 2 }, true) }} emptyText="" ar={ar} />}</div></div></section>}

    {visible('skills') && <section className="public-section public-container"><div className="section-heading"><div><span className="eyebrow">{ar ? 'الخبرة التقنية' : 'TECHNICAL EXPERTISE'}</span><h2>{ar ? 'المجالات والأدوات.' : 'Areas of expertise.'}</h2></div><Link to={pathFor('/skills')} className="section-link">{ar ? 'كل المهارات' : 'All skills'} <ArrowUpRight size={16} /></Link></div>
      {skills.length ? <div className="expertise-grid">{Array.from(new Set(skills.map(skill => String(skill.category || 'Other')))).slice(0, 4).map(category => <div className="expertise-card" key={category}><span className="expertise-icon"><Code2 size={18} /></span><h3>{category}</h3><p>{skills.filter(skill => String(skill.category || 'Other') === category).map(skill => localized(skill as Record<string, unknown>, 'name', language)).join(' · ')}</p></div>)}</div> : <SectionFeedback loading={loading.skills} error={errors.skills} onRetry={() => void load<PublicItem[]>('skills', '/public/skills', setSkills, { page: 1, page_size: 8 }, true)} emptyText={ar ? 'لم تتم إضافة مهارات بعد.' : 'No skills have been published yet.'} ar={ar} />}
    </section>}

    {visible('research') && <section className="public-section research-band"><div className="public-container"><div className="section-heading"><div><span className="eyebrow">{ar ? 'البحث والكتابة التقنية' : 'RESEARCH & TECHNICAL WRITING'}</span><h2>{ar ? 'أسئلة تستحق البحث.' : 'Questions worth investigating.'}</h2></div><Link to={pathFor('/research')} className="section-link">{ar ? 'كل الأبحاث' : 'Explore research'} <ArrowUpRight size={16} /></Link></div>
      {research.length ? <div className="research-preview-grid">{research.map(item => <Link to={pathFor(`/research/${item.slug}`)} className="research-preview" key={item.id}><span className="research-preview-icon"><BrainCircuit size={21} /></span><div><span>{item.category || 'Research'}{item.publication_date ? ` · ${item.publication_date}` : ''}</span><h3>{localized(item, 'title', language)}</h3><p>{localized(item, 'abstract', language).slice(0, 190)}</p></div><ArrowUpRight size={17} /></Link>)}</div> : <SectionFeedback loading={loading.research} error={errors.research} onRetry={() => void load<PublicItem[]>('research', '/public/research', setResearch, { featured: true, page: 1, page_size: 2 }, true)} emptyText={ar ? 'لا توجد أبحاث منشورة بعد.' : 'No research has been published yet.'} ar={ar} />}
      {articles.length ? <div className="home-articles-row">{articles.map(item => <Link to={pathFor(`/blog/${item.slug}`)} className="home-article-link" key={item.id}><span className="eyebrow">{item.category || 'ARTICLE'}</span><strong>{localized(item, 'title', language)}</strong><small>{String(item.reading_time || 1)} {ar ? 'دقيقة قراءة' : 'min read'} <ArrowUpRight size={13} /></small></Link>)}</div> : <SectionFeedback loading={loading.articles} error={errors.articles} onRetry={() => void load<PublicItem[]>('articles', '/public/articles', setArticles, { page: 1, page_size: 2 }, true)} emptyText={ar ? 'لا توجد مقالات منشورة بعد.' : 'No articles have been published yet.'} ar={ar} />}
    </div></section>}

    {visible('contact') && <section className="contact-cta public-container"><div><span className="eyebrow">{ar ? 'لنبنِ شيئًا جيدًا' : 'HAVE A PROJECT IN MIND?'}</span><h2>{ar ? 'لنتحدث عن الفكرة التالية.' : 'Let’s make the next idea happen.'}</h2><p>{ar ? 'للتعاون أو مناقشة تحدٍ هندسي أو فكرة تقنية.' : 'Open to thoughtful conversations, engineering challenges and collaborations.'}</p></div><Link to={pathFor('/contact')} className="button button-white">{ar ? 'ابدأ محادثة' : 'Start a conversation'} <ArrowUpRight size={17} /></Link><div className="cta-glow" /></section>}
  </div>
}