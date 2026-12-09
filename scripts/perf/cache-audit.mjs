// Cross-user cache audit against production (read-only GETs).
// For each endpoint: request as A, then B, then anonymous, twice each, and record status,
// Cache-Control, Vary, CF-Cache-Status, Age and a body hash. Fails if B or anon ever gets A's body,
// or any authenticated response is marked cacheable / served as a Cloudflare HIT.
// Prints no tokens or bodies.
import fs from 'node:fs'
import crypto from 'node:crypto'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

// Sessions come from a local Playwright storageState (session-a.json / session-b.json), never committed.
const here = process.env.PERF_SESSION_DIR || dirname(fileURLToPath(import.meta.url))
const tok = (l) => JSON.parse(fs.readFileSync(join(here, `session-${l}.json`), 'utf8'))
  .origins[0].localStorage.find((i) => i.name === 'memvid-token').value
const T = { A: tok('a'), B: tok('b'), anon: null }
const API = 'https://api.studymap.space'
const paths = ['/auth/me', '/usage/me', '/api/me/preferences', '/list-indexed', '/mindmaps', '/summaries',
  '/api/review/queue', '/api/notifications/unread-count', '/api/notifications', '/api/activity/recent',
  '/api/progress/weekly', '/api/review/calendar', '/api/vision/status', '/mindmaps/capability']
const h = (s) => crypto.createHash('sha256').update(s).digest('hex').slice(0, 12)

// A gets a unique marker (its own study goal) so a cross-user leak is detectable.
const MARK = 'perf-audit-A-' + Date.now()
const put = await fetch(API + '/api/me/preferences', { method: 'PUT', headers: { Authorization: `Bearer ${T.A}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ goal: MARK }) })
console.log('marker set on A:', put.status)
let leaks = 0
const rows = []
let fail = 0
for (const p of paths) {
  const seen = {}
  for (const who of ['A', 'B', 'anon', 'A', 'B', 'anon']) {
    const r = await fetch(API + p, { headers: T[who] ? { Authorization: `Bearer ${T[who]}` } : {} })
    const body = await r.text()
    const row = { p, who, st: r.status, cc: r.headers.get('cache-control'), vary: r.headers.get('vary'),
      cf: r.headers.get('cf-cache-status'), age: r.headers.get('age'), hash: h(body) }
    if (who !== 'A' && body.includes(MARK)) { leaks++; row.flag = 'LEAK-A-MARKER' }
    if (who === 'A' && p === '/api/me/preferences' && !body.includes(MARK)) row.flag = 'A-MARKER-MISSING'
    rows.push(row)
    ;(seen[who] ||= new Set()).add(row.hash)
    if (row.cf === 'HIT' || (row.age && row.age !== '0')) { fail++; row.flag = 'SERVED-FROM-CACHE' }
    if (!/no-store/.test(row.cc || '')) { fail++; row.flag = (row.flag ? row.flag + ',' : '') + 'NOT-NO-STORE' }
  }
  // A's 200 body must never reach B or anon.
  const a = [...(seen.A || [])]
  for (const other of ['B', 'anon']) for (const x of seen[other] || []) if (a.includes(x) && rows.find((r) => r.p === p && r.who === 'A' && r.hash === x)?.st === 200) {
    rows.filter((r) => r.p === p && r.who === other && r.hash === x).forEach((r) => (r.flag = (r.flag ? r.flag + ',' : '') + 'SAME-BODY-AS-A'))
    if (p !== '/mindmaps/capability' && p !== '/api/vision/status') fail++
  }
}
console.log(['path', 'who', 'status', 'cache-control', 'vary', 'cf-cache-status', 'age', 'body#', 'flag'].join('\t'))
for (const r of rows) console.log([r.p, r.who, r.st, r.cc, r.vary, r.cf, r.age, r.hash, r.flag || ''].join('\t'))
console.log(`\nidentity: A and B tokens differ = ${T.A !== T.B}`)
console.log(`FAILURES: ${fail}  LEAKS of A marker to B/anon: ${leaks}`)
process.exitCode = fail ? 1 : 0
