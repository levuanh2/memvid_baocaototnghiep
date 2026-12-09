// Median and p75 per (path, profile, cache) from measure.mjs JSON lines on stdin.
import { createInterface } from 'node:readline'

const groups = new Map()
for await (const line of createInterface({ input: process.stdin })) {
  if (!line.startsWith('{')) continue
  const r = JSON.parse(line)
  const k = `${r.path} ${r.profile} ${r.cache}`
  if (!groups.has(k)) groups.set(k, [])
  groups.get(k).push(r)
}
const q = (xs, p) => { const s = xs.filter((x) => x != null).sort((a, b) => a - b); return s.length ? s[Math.min(s.length - 1, Math.floor(p * (s.length - 1) + 0.5))] : null }
const f = (v, d = 0) => (v == null ? '-' : v.toFixed(d))
console.log('| path | profile | cache | n | TTFB ms | FCP ms (p50/p75) | LCP ms (p50/p75) | CLS | requests | transfer KB | JS KB |')
console.log('|---|---|---|---|---|---|---|---|---|---|---|')
for (const [k, rs] of groups) {
  const [path, profile, cache] = k.split(' ')
  const m = (key, p = 0.5) => q(rs.map((r) => r[key]), p)
  console.log(`| ${path} | ${profile} | ${cache} | ${rs.length} | ${f(m('ttfb'))} | ${f(m('fcp'))} / ${f(m('fcp', 0.75))} | ${f(m('lcp'))} / ${f(m('lcp', 0.75))} | ${f(m('cls'), 3)} | ${f(m('requests'))} | ${f(m('transferKB'), 1)} | ${f(m('jsKB'), 1)} |`)
}
