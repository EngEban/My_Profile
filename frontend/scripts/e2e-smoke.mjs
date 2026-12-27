// End-to-end smoke test against a running site (no extra dependencies).
// Usage: E2E_BASE_URL=http://localhost:8080 npm run test:e2e
// Checks public routes in both languages and the API health endpoint.
const base = (process.env.E2E_BASE_URL || 'http://localhost:8080').replace(/\/$/, '')
const routes = ['/en', '/ar', '/en/about', '/ar/about', '/en/projects', '/en/blog',
  '/en/skills', '/en/contact', '/sitemap.xml', '/robots.txt']
let failures = 0
for (const route of routes) {
  try {
    const res = await fetch(base + route, { redirect: 'follow' })
    const text = await res.text()
    const ok = res.ok && text.length > 0
    console.log(`${ok ? 'PASS' : 'FAIL'} ${route} -> ${res.status}`)
    if (!ok) failures += 1
    if (route === '/ar') {
      // Production Nginx serves the prerendered /ar/index.html directory;
      // Vite preview falls back to the SPA shell, so check the directory URL.
      const shell = await (await fetch(base + '/ar/')).text()
      if (!shell.includes('dir="rtl"')) {
        console.log('FAIL /ar/ missing dir=rtl (prerendered shell expected)')
        failures += 1
      }
    }
  } catch (err) {
    console.log(`FAIL ${route} -> ${err.message}`)
    failures += 1
  }
}
try {
  const res = await fetch(`${base}/api/v1/public/profile`)
  console.log(`${res.ok ? 'PASS' : 'FAIL'} /api/v1/public/profile -> ${res.status}`)
  if (!res.ok) failures += 1
} catch (err) {
  console.log(`FAIL /api/v1/public/profile -> ${err.message}`)
  failures += 1
}
if (failures) { console.error(`E2E smoke FAILED (${failures})`); process.exit(1) }
console.log('E2E smoke passed')
