// Build-time prerender of public route shells: correct lang/title/description
// and canonical/hreflang for crawlers without JS. Content itself is hydrated
// by the SPA; run after `vite build` (npm run prerender).
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const dist = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist')
const base = (process.env.PUBLIC_SITE_URL || '').replace(/\/$/, '')
const routes = [
  ['', 'Personal Portfolio', 'Personal portfolio, engineering work, research and technical writing.', 'الملف الشخصي', 'مشاريع هندسية وأبحاث وكتابة تقنية.'],
  ['about', 'About', 'Professional introduction, experience, education and certifications.', 'نبذة مهنية', 'مقدمة مهنية وخبرة وتعليم وشهادات.'],
  ['projects', 'Projects', 'A selection of applications, platforms and engineering work.', 'المشاريع', 'مجموعة من التطبيقات والأنظمة والأعمال الهندسية.'],
  ['research', 'Research', 'Technical investigations, experiments and research notes.', 'الأبحاث', 'دراسات تقنية وتجارب وملاحظات بحثية.'],
  ['blog', 'Writing', 'Articles, tutorials and ideas from the engineering journey.', 'المقالات', 'مقالات ودروس وأفكار من رحلة هندسة البرمجيات.'],
  ['skills', 'Skills', 'Technical skills and tools.', 'المهارات', 'المهارات والأدوات التقنية.'],
  ['contact', 'Contact', 'Start a conversation about a project or technical question.', 'تواصل', 'ابدأ محادثة حول مشروع أو سؤال تقني.'],
]
const shell = await readFile(join(dist, 'index.html'), 'utf8')
const esc = (v) => v.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;')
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
    if (base) {
      html = html.replace('</head>', `    <link rel="canonical" href="${base}${urlPath}" />\n    <link rel="alternate" hreflang="en" href="${base}/en${path ? `/${path}` : ''}" />\n    <link rel="alternate" hreflang="ar" href="${base}/ar${path ? `/${path}` : ''}" />\n  </head>`)
    }
    const target = join(dist, lang, path, 'index.html')
    await mkdir(dirname(target), { recursive: true })
    await writeFile(target, html)
  }
}
console.log(`Prerendered ${routes.length * 2} public route shells`)
