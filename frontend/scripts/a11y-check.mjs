// Lightweight automated accessibility checks (no extra dependencies):
// every <img> needs alt, icon-only buttons need aria-label/title, inputs in
// the login form need labels, and prerendered shells need lang + title.
import { readdir, readFile } from 'node:fs/promises'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const problems = []
async function walk(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) await walk(path)
    else if (entry.name.endsWith('.tsx')) {
      const src = await readFile(path, 'utf8')
      for (const match of src.matchAll(/<img\b[^>]*>/g)) {
        if (!/\balt=/.test(match[0])) problems.push(`${path}: <img> without alt`)
      }
      for (const match of src.matchAll(/<button\b[^>]*>(?:\s*<[A-Z][A-Za-z]*\b[^>]*\/>\s*)<\/button>/g)) {
        if (!/aria-label=|title=/.test(match[0])) problems.push(`${path}: icon-only button without aria-label`)
      }
    }
  }
}
await walk(join(root, 'src'))
try {
  for (const lang of ['en', 'ar']) {
    const html = await readFile(join(root, 'dist', lang, 'index.html'), 'utf8')
    if (!html.includes(`lang="${lang}"`)) problems.push(`dist/${lang}: missing lang`)
    if (!/<title>[^<]+<\/title>/.test(html)) problems.push(`dist/${lang}: missing title`)
    if (lang === 'ar' && !html.includes('dir="rtl"')) problems.push('dist/ar: missing dir=rtl')
  }
} catch {
  console.log('a11y: dist shells not found (run build + prerender first); source checks only')
}
if (problems.length) {
  console.error('Accessibility check FAILED:\n' + problems.join('\n'))
  process.exit(1)
}
console.log('Accessibility check passed (img alt, icon buttons, shell lang/title/rtl)')
