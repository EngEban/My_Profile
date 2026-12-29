// Build-time prerender of public route shells: correct lang/title/description
// and canonical/hreflang for crawlers without JS. Content itself is hydrated
// by the SPA; run after `vite build` (npm run prerender).
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const dist = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist')
const base = (process.env.PUBLIC_SITE_URL || '').replace(/\/$/, '')
// Shell titles match the SPA's useSeo pattern: "<page> | <site>".
const routes = [
  ['', 'Home | Eban Tbail', 'Software engineering projects, practical AI systems and technical research.', 'الرئيسية | إيبان طبيل', 'معرض أعمال هندسي للمشاريع والأنظمة الذكية والأبحاث التقنية.'],
  ['about', 'About | Eban Tbail', 'Professional introduction, experience, education and certifications.', 'من أنا | إيبان طبيل', 'مقدمة مهنية وخبرة وتعليم وشهادات.'],
  ['projects', 'Projects | Eban Tbail', 'A selection of applications, platforms and engineering work.', 'المشاريع | إيبان طبيل', 'مجموعة من التطبيقات والأنظمة والأعمال الهندسية.'],
  ['research', 'Research | Eban Tbail', 'Technical investigations, experiments and research notes.', 'الأبحاث | إيبان طبيل', 'دراسات تقنية وتجارب وملاحظات بحثية.'],
  ['blog', 'Blog | Eban Tbail', 'Articles, tutorials and ideas from the engineering journey.', 'المدونة | إيبان طبيل', 'مقالات ودروس وأفكار من رحلة هندسة البرمجيات.'],
  ['skills', 'Skills | Eban Tbail', 'Technical skills and tools.', 'المهارات | إيبان طبيل', 'المهارات والأدوات التقنية.'],
  ['contact', 'Contact | Eban Tbail', 'Start a conversation about a project or technical question.', 'تواصل معي | إيبان طبيل', 'ابدأ محادثة حول مشروع أو سؤال تقني.'],
]
const shell = await readFile(join(dist, 'index.html'), 'utf8')
const esc = (v) => v.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;')
const stripMarkdown = (v) => String(v || '')
  .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
  .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
  .replace(/<[^>]+>/g, ' ')
  .replace(/^[#>*+\-\s]+/gm, ' ')
  .replace(/[*_`~]+/g, '')
  .replace(/\s+/g, ' ').trim()
// Default social image: the bundled identity portrait (hashed by Vite).
let defaultOgImage = ''
try {
  const asset = (await readdir(join(dist, 'assets'))).find((name) => /^portrait-.*\.webp$/.test(name))
  if (asset) defaultOgImage = `${base}/assets/${asset}`
} catch { /* no assets dir: shells keep no og:image */ }
const socialTags = (title, desc) => [
  `    <meta name="twitter:title" content="${esc(title)}" />`,
  `    <meta name="twitter:description" content="${esc(desc)}" />`,
  ...(defaultOgImage ? [
    `    <meta property="og:image" content="${esc(defaultOgImage)}" />`,
    `    <meta name="twitter:image" content="${esc(defaultOgImage)}" />`,
  ] : []),
].join('\n') + '\n'
for (const [path, enTitle, enDesc, arTitle, arDesc] of routes) {
  for (const lang of ['en', 'ar']) {
    const title = lang === 'ar' ? arTitle : enTitle
    const desc = lang === 'ar' ? arDesc : enDesc
    const urlPath = `/${lang}${path ? `/${path}` : ''}`
    let html = shell
      .replace('<html lang="en">', `<html lang="${lang}"${lang === 'ar' ? ' dir="rtl"' : ''}>`)
      .replace(/<title>.*?<\/title>/, `<title>${esc(title)}</title>`)
      .replace(/<meta name="description" content=".*?" \/>/, `<meta name="description" content="${esc(desc)}" />`)
      .replace(/<meta property="og:title" content=".*?" \/>/, `<meta property="og:title" content="${esc(title)}" />`)
      .replace(/<meta property="og:description" content=".*?" \/>/, `<meta property="og:description" content="${esc(desc)}" />`)
    html = html
      .replace(/<meta name="twitter:title" content=".*?" \/>/, `<meta name="twitter:title" content="${esc(title)}" />`)
      .replace(/<meta name="twitter:description" content=".*?" \/>/, `<meta name="twitter:description" content="${esc(desc)}" />`)
      .replace('</head>', `${defaultOgImage ? `    <meta property="og:image" content="${esc(defaultOgImage)}" />\n    <meta name="twitter:image" content="${esc(defaultOgImage)}" />\n` : ''}    <link rel="alternate" hreflang="x-default" href="${base}/en${path ? `/${path}` : ''}" />\n  </head>`)
    if (base) {
      html = html.replace('</head>', `    <link rel="canonical" href="${base}${urlPath}" />\n    <link rel="alternate" hreflang="en" href="${base}/en${path ? `/${path}` : ''}" />\n    <link rel="alternate" hreflang="ar" href="${base}/ar${path ? `/${path}` : ''}" />\n  </head>`)
    }
    const target = join(dist, lang, path, 'index.html')
    await mkdir(dirname(target), { recursive: true })
    await writeFile(target, html)
  }
}
console.log(`Prerendered ${routes.length * 2} public route shells`)

// --- Dynamic detail prerender -------------------------------------------------
// Set PRERENDER_API_URL (e.g. http://localhost:8000/api/v1) at build time to
// also prerender every published project/research/article/custom page with its
// real title/description/OG/JSON-LD and a <noscript> content summary, so
// crawlers and link previews see content without executing JS. Without it,
// only the static route shells above are generated (documented behaviour).
const apiBase = (process.env.PRERENDER_API_URL || '').replace(/\/$/, '')
if (apiBase) {
  const kinds = [
    ['projects', 'projects'], ['research', 'research'],
    ['blog', 'articles'], ['pages', 'pages/navigation'],
  ]
  let detailCount = 0
  for (const [route, endpoint] of kinds) {
    let items = []
    try {
      const res = await fetch(`${apiBase}/public/${endpoint}?page=1&page_size=50`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      items = Array.isArray(data) ? data : (data.items || [])
    } catch (err) {
      console.error(`Prerender: failed to fetch ${endpoint}: ${err.message}`)
      process.exitCode = 1
      continue
    }
    for (const item of items) {
      if (!item.slug) continue
      for (const lang of ['en', 'ar']) {
        const ar = lang === 'ar'
        const title = (ar && item.title_ar) || item.seo_title || item.title || item.slug
        const desc = item.seo_description || (ar && (item.excerpt_ar || item.abstract_ar)) ||
          item.excerpt || item.abstract || item.description || ''
        const summary = stripMarkdown(desc).slice(0, 500)
        const urlPath = `/${lang}/${route}/${encodeURIComponent(item.slug)}`
        const jsonLd = JSON.stringify({
          '@context': 'https://schema.org',
          '@type': endpoint === 'articles' ? 'Article' : 'CreativeWork',
          headline: title, description: summary,
          ...(base ? { url: `${base}${urlPath}` } : {}),
        }).replaceAll('<', '\\u003c')
        const pageTitle = `${title} | ${ar ? 'إيبان طبيل' : 'Eban Tbail'}`
        let html = shell
          .replace('<html lang="en">', `<html lang="${lang}"${ar ? ' dir="rtl"' : ''}>`)
          .replace(/<title>.*?<\/title>/, `<title>${esc(pageTitle)}</title>`)
          .replace(/<meta name="description" content=".*?" \/>/, `<meta name="description" content="${esc(summary)}" />`)
          .replace(/<meta property="og:title" content=".*?" \/>/, `<meta property="og:title" content="${esc(pageTitle)}" />`)
          .replace(/<meta property="og:description" content=".*?" \/>/, `<meta property="og:description" content="${esc(summary)}" />`)
          .replace('</head>', `    <script type="application/ld+json">${jsonLd}</script>\n` +
            socialTags(pageTitle, summary) +
            `    <link rel="alternate" hreflang="x-default" href="${base}/en/${route}/${encodeURIComponent(item.slug)}" />\n` +
            (base ? `    <link rel="canonical" href="${base}${urlPath}" />\n` +
              `    <link rel="alternate" hreflang="en" href="${base}/en/${route}/${encodeURIComponent(item.slug)}" />\n` +
              `    <link rel="alternate" hreflang="ar" href="${base}/ar/${route}/${encodeURIComponent(item.slug)}" />\n` : '') +
            '  </head>')
          .replace('</body>', `    <noscript><main><h1>${esc(String(title))}</h1><p>${esc(summary)}</p></main></noscript>\n  </body>`)
        const target = join(dist, lang, route, item.slug, 'index.html')
        await mkdir(dirname(target), { recursive: true })
        await writeFile(target, html)
        detailCount += 1
      }
    }
  }
  console.log(`Prerendered ${detailCount} dynamic detail pages from ${apiBase}`)
} else {
  console.log('PRERENDER_API_URL not set: dynamic detail pages not prerendered')
}
