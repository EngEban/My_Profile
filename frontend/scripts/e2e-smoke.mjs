// End-to-end smoke test against a running site (no extra dependencies).
// Usage: E2E_BASE_URL=http://localhost:8080 npm run test:e2e
// Checks public routes in both languages, prerender shells, SEO files and
// the public API surface. It never submits forms or mutates content.
const base = (process.env.E2E_BASE_URL || 'http://localhost:8080').replace(/\/$/, '')
const timeoutMs = Number(process.env.E2E_TIMEOUT_MS || 10000)
const routes = [
  '/en', '/ar', '/en/about', '/ar/about', '/en/projects', '/ar/projects',
  '/en/blog', '/ar/blog', '/en/skills', '/ar/skills', '/en/contact',
  '/ar/contact', '/login', '/sitemap.xml', '/robots.txt',
]
const apiRoutes = [
  '/api/v1/public/profile', '/api/v1/public/projects',
  '/api/v1/public/articles', '/api/v1/public/skills',
  '/api/v1/public/experiences', '/api/v1/public/education',
  '/api/v1/public/certifications', '/api/v1/public/pages/navigation',
  '/api/v1/public/settings',
]
let failures = 0
async function get(path) {
  return fetch(base + path, {
    redirect: 'follow',
    signal: AbortSignal.timeout(timeoutMs),
    headers: { accept: 'text/html,application/json,text/plain,*/*' },
  })
}
function fail(message) { console.log(`FAIL ${message}`); failures += 1 }

for (const route of routes) {
  try {
    const res = await get(route)
    const text = await res.text()
    if (!res.ok || text.length === 0) fail(`${route} -> ${res.status} (${text.length} bytes)`)
    else console.log(`PASS ${route} -> ${res.status}`)
    if (route === '/sitemap.xml' && !text.includes('<urlset')) fail('/sitemap.xml missing <urlset>')
    if (route === '/robots.txt' && !/user-agent:/i.test(text)) fail('/robots.txt missing User-agent')
  } catch (err) {
    fail(`${route} -> ${err.message}`)
  }
}

// Prerendered language shells must carry correct lang/dir/title metadata.
for (const [path, lang, dir] of [['/en/', 'en', 'ltr'], ['/ar/', 'ar', 'rtl']]) {
  try {
    const html = await (await get(path)).text()
    if (!html.includes(`lang="${lang}"`)) fail(`${path} missing lang=${lang}`)
    if (dir === 'rtl' && !html.includes('dir="rtl"')) fail(`${path} missing dir=rtl`)
    if (dir === 'ltr' && html.includes('dir="rtl"')) fail(`${path} unexpected dir=rtl`)
    if (!/<title>[^<]+<\/title>/.test(html)) fail(`${path} missing title`)
    if (!/<meta[^>]+name="viewport"/.test(html)) fail(`${path} missing viewport meta`)
  } catch (err) {
    fail(`${path} shell -> ${err.message}`)
  }
}

for (const route of apiRoutes) {
  try {
    const res = await get(route)
    const type = res.headers.get('content-type') || ''
    const body = await res.json().catch(() => null)
    if (!res.ok || !type.includes('application/json') || body === null) {
      fail(`${route} -> ${res.status} ${type || 'no content-type'}`)
    } else {
      console.log(`PASS ${route} -> ${res.status}`)
    }
  } catch (err) {
    fail(`${route} -> ${err.message}`)
  }
}

if (failures) { console.error(`E2E smoke FAILED (${failures})`); process.exit(1) }
console.log('E2E smoke passed')
