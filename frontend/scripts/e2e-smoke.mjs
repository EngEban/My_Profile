// End-to-end smoke test against a running site (no extra dependencies).
// Usage: E2E_BASE_URL=http://localhost:8080 npm run test:e2e
// Checks public routes in both languages, prerender shells, SEO files and
// the public API surface. It never submits forms or mutates content.
const base = (process.env.E2E_BASE_URL || 'http://localhost:8080').replace(/\/$/, '')
const timeoutMs = Number(process.env.E2E_TIMEOUT_MS || 10000)
const routes = [
  '/en', '/ar', '/en/about', '/ar/about', '/en/projects', '/ar/projects',
  '/en/research', '/ar/research', '/en/blog', '/ar/blog', '/en/skills',
  '/ar/skills', '/en/contact', '/ar/contact', '/admin/login',
  '/sitemap.xml', '/robots.txt',
]
const apiRoutes = [
  '/api/v1/public/profile', '/api/v1/public/projects',
  '/api/v1/public/articles', '/api/v1/public/skills',
  '/api/v1/public/experiences', '/api/v1/public/education',
  '/api/v1/public/certifications', '/api/v1/public/pages/navigation',
  '/api/v1/public/settings',
]
const adminRoutes = [
  '/api/v1/admin/agent/control/settings',
  '/api/v1/admin/agent/control/providers',
  '/api/v1/admin/agent/control/notifications',
  '/api/v1/admin/agent/control/revisions',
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
    // Content assertions, not just status codes.
    if (route === '/en' && !text.includes('Eban Tbail')) fail('/en shell missing site title')
    if (route === '/admin/login' && !text.includes('id="root"')) fail('/admin/login missing SPA root')
    if ((route === '/en/research' || route === '/ar/research') && !/<title>[^<]+<\/title>/.test(text)) fail(`${route} missing title`)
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

// A real detail route from the API (first published project, if any).
try {
  const list = await (await get('/api/v1/public/projects?page=1&page_size=1')).json().catch(() => null)
  const slug = list?.items?.[0]?.slug
  if (slug) {
    const res = await get(`/en/projects/${encodeURIComponent(slug)}`)
    const text = await res.text()
    if (!res.ok || !text.includes('id="root"')) fail(`/en/projects/${slug} -> ${res.status}`)
    else console.log(`PASS /en/projects/${slug} (detail) -> ${res.status}`)
  } else {
    console.log('SKIP detail route: no published project in API')
  }
} catch (err) {
  fail(`detail route -> ${err.message}`)
}

for (const route of apiRoutes) {
  try {
    const res = await get(route)
    const type = res.headers.get('content-type') || ''
    const body = await res.json().catch(() => null)
    if (!res.ok || !type.includes('application/json') || body === null) {
      fail(`${route} -> ${res.status} ${type || 'no content-type'}`)
    } else if (route.endsWith('/profile') && !('display_name' in body)) {
      fail(`${route} missing display_name`)
    } else if (route.endsWith('/settings') && (typeof body !== 'object' || Array.isArray(body))) {
      fail(`${route} settings is not an object`)
    } else {
      console.log(`PASS ${route} -> ${res.status}`)
    }
  } catch (err) {
    fail(`${route} -> ${err.message}`)
  }
}

// Admin agent-control endpoints must reject unauthenticated callers.
// (Full browser interaction tests need a browser runner; this smoke
// covers the auth boundary of every control tab's API.)
for (const route of adminRoutes) {
  try {
    const res = await get(route)
    if (res.status !== 401 && res.status !== 403) {
      fail(`${route} unauthenticated -> ${res.status} (expected 401/403)`)
    } else {
      console.log(`PASS ${route} unauthenticated -> ${res.status}`)
    }
  } catch (err) {
    fail(`${route} -> ${err.message}`)
  }
}

if (failures) { console.error(`E2E smoke FAILED (${failures})`); process.exit(1) }
console.log('E2E smoke passed')
