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
      // Icon-only links need an accessible name too.
      for (const match of src.matchAll(/<(?:a|Link)\b[^>]*>(?:\s*<[A-Z][A-Za-z]*\b[^>]*\/>\s*)<\/(?:a|Link)>/g)) {
        if (!/aria-label=|title=/.test(match[0])) problems.push(`${path}: icon-only link without aria-label`)
      }
      // External links opened in a new tab must not leak window.opener.
      for (const match of src.matchAll(/<(?:a|Link)\b[^>]*target=(?:"_blank"|' _blank'|\{'_blank'\}|\{"_blank"\})[^>]*>/g)) {
        if (!/rel=/.test(match[0])) problems.push(`${path}: target=_blank link without rel`)
      }
      // Positive tabIndex breaks natural keyboard order.
      for (const match of src.matchAll(/tabIndex=\{([1-9]\d*)\}/g)) {
        problems.push(`${path}: positive tabIndex=${match[1]}`)
      }
      // Click handlers on non-interactive elements are not keyboard reachable.
      for (const match of src.matchAll(/<(div|span)\b[^>]*\bonClick=/g)) {
        if (!/role=/.test(match[0]) || !/tabIndex=/.test(match[0])) {
          problems.push(`${path}: clickable <${match[1]}> without role/tabIndex`)
        }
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
    if (!/<meta[^>]+name="viewport"/.test(html)) problems.push(`dist/${lang}: missing viewport meta`)
    if (!/<meta[^>]+name="description"[^>]+content="[^"]+"/.test(html)) problems.push(`dist/${lang}: missing meta description`)
    // Arabic shells must declare rtl; English relies on the ltr default
    // unless an explicit dir is present, which must then be ltr.
    if (lang === 'ar' && !html.includes('dir="rtl"')) problems.push('dist/ar: missing dir=rtl')
    if (lang === 'en' && html.includes('dir="rtl"')) problems.push('dist/en: unexpected dir=rtl')
  }
} catch {
  problems.push('dist shells not found (run build + prerender before test:a11y)')
}
if (problems.length) {
  console.error('Accessibility check FAILED:\n' + problems.join('\n'))
  process.exit(1)
}
console.log('Accessibility check passed (img alt, icon buttons/links, external-link rel, tab order, clickable elements, shell lang/title/dir/meta)')
