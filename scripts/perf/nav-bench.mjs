// Navigation benchmark for the signed-in StudyMap pages (perf brief 2026-12-10).
//
// Two targets, same metrics:
//   prod: the live site with a saved session (storage state JSON with the memvid-token).
//   lab:  a local `vite preview` of any build, its API answered by fixtures below with FIXED
//         per-endpoint delays (taken from production waterfalls), so two builds compare under
//         identical data and latency. Build with VITE_API_BASE=http://localhost:8080.
//
// Scenarios per route:
//   cold    new browser context (empty HTTP cache), full load of the URL
//   warm    same context, full reload (HTTP cache warm, app memory empty)
//   return  in-app: route A ready -> SPA navigate to B -> ready -> SPA navigate back to A;
//           times measured from the back navigation (what "quay lại menu" feels like)
//
// Metrics (ms from navigation start, or from the SPA navigation for `return`):
//   shell   page heading (h1) visible
//   first   first data block visible (route-specific selectors, outside any loading region)
//   ready   nothing marked aria-busy and no "Đang tải" text left in <main>
//   <name>  each section's first visible moment (route-specific)
//   FCP/LCP/CLS from PerformanceObserver (direct loads only; CLS also for return, since the nav)
//   api     GET requests to the API, duplicates, response bytes
// Reports the median of N samples. No p95: N is far below what a percentile needs.
//
// Usage:
//   node scripts/perf/nav-bench.mjs prod <session.json> [runs] [profile]
//   node scripts/perf/nav-bench.mjs lab  <http://localhost:4173> [runs] [profile]
//   profile: desktop (1440x900, no throttling) | mobile (390x844, slow 4G, CPU 4x)
// Needs @playwright/test (resolved from FE/node_modules).
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const req = createRequire(join(here, '../../FE/package.json'))
const pw = await import(pathToFileURL(req.resolve('@playwright/test')).href)
const { chromium } = pw.chromium ? pw : pw.default

const [target, arg, runsArg, profileArg] = process.argv.slice(2)
const RUNS = Number(runsArg || 5)
const PROFILE = profileArg || 'desktop'
if (!['prod', 'lab'].includes(target) || !arg) {
  console.error('usage: nav-bench.mjs prod <session.json> | lab <baseUrl> [runs] [desktop|mobile]')
  process.exit(2)
}
const BASE = target === 'prod' ? 'https://studymap.space' : arg.replace(/\/$/, '')
const API = target === 'prod' ? 'https://api.studymap.space' : 'http://localhost:8080'

const PROFILES = {
  desktop: { viewport: { width: 1440, height: 900 } },
  // Chrome DevTools "Slow 4G"-like: 562.5 ms RTT is too harsh for VN 4G; use 150 ms, 1.6/0.75 Mbps.
  mobile: { viewport: { width: 390, height: 844 }, net: { latency: 150, down: 1.6e6 / 8, up: 0.75e6 / 8 }, cpu: 4 },
}
const prof = PROFILES[PROFILE]

// Section selectors: an element counts only when visible, outside [role=status], and without
// "Đang tải" in its text.
const ROUTES = {
  '/app/study/dashboard': {
    first: '.dash-hero__title, [aria-labelledby=dash-recent] .dash-activity, [aria-labelledby=dash-recent] .dash-card__empty, [aria-labelledby=dash-practice] .dash-stats, [aria-labelledby=dash-practice] .dash-note, main .surface-card.text-center',
    sections: {
      top: '.dash-hero__title, main .surface-card.text-center',
      recent: '[aria-labelledby=dash-recent] .dash-activity, [aria-labelledby=dash-recent] .dash-card__empty',
      week: '[aria-labelledby=dash-week] .dash-week, [aria-labelledby=dash-week] .dash-card__empty',
      practice: '[aria-labelledby=dash-practice] .dash-stats, [aria-labelledby=dash-practice] .dash-note',
    },
  },
  '/app/study/progress': {
    first: '.lp-page .stat-row, .lp-thesis',
    sections: { stats: '.lp-page .stat-row', thesis: '.lp-thesis', chart: '.lp-trend, #lp-trend', concepts: '#lp-concepts', attempts: '#lp-attempts' },
  },
  '/app/study': { first: 'main [data-doc-id], main article, main li a[href*="/app"], main .surface-card', sections: {} },
  '/app/study/review': { first: 'main section h2', sections: {} },
  '/app/notifications': { first: 'main ul li, main .surface-card', sections: {} },
}
const RETURN_PAIRS = [['/app/study/dashboard', '/app/study/progress'], ['/app/study/progress', '/app/study/dashboard'], ['/app/study', '/app/study/dashboard'], ['/app/study/review', '/app/study/dashboard'], ['/app/notifications', '/app/study/dashboard']]

const INIT = () => {
  window.__perf = { lcp: 0, cls: 0, t0: 0, marks: {} }
  new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__perf.lcp = e.startTime })
    .observe({ type: 'largest-contentful-paint', buffered: true })
  // Shift sources are kept for NAV_BENCH_SHIFTS=1 (element tag/id/classes only, no text).
  const name = (n) => n && n.nodeType === 1 ? `${n.tagName.toLowerCase()}${n.id ? '#' + n.id : ''}.${String(n.className || '').trim().split(/\s+/).slice(0, 3).join('.')}` : '?'
  window.__perf.shifts = []
  new PerformanceObserver((l) => {
    for (const e of l.getEntries()) {
      if (e.hadRecentInput || e.startTime < window.__perf.t0) continue
      window.__perf.cls += e.value
      window.__perf.shifts.push(`${e.value.toFixed(4)} @${Math.round(e.startTime - window.__perf.t0)}ms ${(e.sources || []).map((s) => name(s.node)).join(' | ')}`)
    }
  }).observe({ type: 'layout-shift', buffered: true })
}

// Runs in the page: poll each frame, stamp the first time each selector matches.
const WATCH = ({ spec, t0 }) => {
  const P = window.__perf
  P.t0 = t0; P.marks = {}; P.cls = 0; P.shifts = []
  const shown = (sel) => [...document.querySelectorAll(sel)].some((el) => {
    if (el.closest('[role=status]') || /Đang tải/.test(el.textContent || '')) return false
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0
  })
  const ready = () => {
    const main = document.querySelector('main')
    return !!main && !main.querySelector('[aria-busy="true"]') && main.getAttribute('aria-busy') !== 'true' && !/Đang tải/.test(main.innerText)
  }
  const want = { shell: 'main h1', first: spec.first, ...spec.sections }
  const tick = () => {
    const now = performance.now() - t0
    for (const [k, sel] of Object.entries(want)) if (P.marks[k] == null && shown(sel)) P.marks[k] = now
    if (P.marks.ready == null && P.marks.shell != null && ready()) P.marks.ready = now
    if (P.marks.ready == null || Object.keys(want).some((k) => P.marks[k] == null && now < 30000)) {
      if (now < 30000) requestAnimationFrame(tick)
    }
  }
  tick()
}

// ── lab API: fixture bodies + fixed delays (ms) ───────────────────────────
const now = Date.now()
const iso = (h) => new Date(now - h * 3600e3).toISOString()
const DOCS = Array.from({ length: 12 }, (_, i) => ({
  document_id: `d${i}`, source_stem: `doc${i}`, title: `Tài liệu ${i + 1}.pdf`, display_name: `Tài liệu ${i + 1}`,
  status: 'completed', ingest_status: 'index_ready', file_type: i % 3 ? 'pdf' : 'docx', created_at: iso(200 + i),
  last_opened_at: iso(2 + i * 5), last_workspace: 'summary', collection_ids: [],
  ai: { index: 'ready', summary: { state: 'ready' }, mindmap: { state: i % 2 ? 'ready' : 'not_generated' }, studymap: { state: 'not_generated' }, quiz: { ready: true, count: 1 }, review: { ready: false } },
}))
const ATTEMPTS = Array.from({ length: 24 }, (_, i) => ({ attempt_id: `a${i}`, quiz_id: `q${i % 6}`, quiz_title: `Quiz ${i + 1}`, status: 'graded',
  score: 6, max_score: 10, percentage: 40 + (i * 7) % 55, submitted_at: iso(10 + i * 20), duration_seconds: 300, quiz_type: 'diagnostic' }))
const CONCEPTS = Array.from({ length: 18 }, (_, i) => ({ concept_name: `Khái niệm ${i + 1}`, status: i % 3 ? 'review_needed' : 'mastered',
  mastery_score: 0.3 + (i % 7) / 10, first_mastery_score: 0.2 + (i % 5) / 10, attempt_count: 1 + (i % 3), document_id: `d${i % 4}`, last_attempt_id: `a${i}` }))
const days = Array.from({ length: 7 }, (_, i) => ({ date: `2026-12-${String(7 + i).padStart(2, '0')}`, minutes: i * 4, events: i }))
const LAB = [
  // [path regexp, delay ms, body]
  [/^\/auth\/me$/, 700, { user: { id: 'lab-user', email: 'lab@studymap.test', display_name: 'Lab', provider: 'local', onboarded: true } }],
  [/^\/api\/library$/, 2600, { documents: DOCS, collections: [] }],
  [/^\/api\/documents$/, 1200, { documents: DOCS }],
  [/^\/api\/collections$/, 800, { collections: [] }],
  [/^\/api\/progress\/overview$/, 1700, { document_count: 12, quiz_count: 6, attempt_count: 24, average_percentage: 63, mastered_concept_count: 6, weak_concept_count: 12, completion_rate: 0.8 }],
  [/^\/api\/progress\/concepts$/, 1500, { concepts: CONCEPTS }],
  [/^\/api\/progress\/attempts$/, 1300, { attempts: ATTEMPTS }],
  [/^\/api\/progress\/weekly$/, 1400, { days }],
  [/^\/api\/activity\/recent$/, 1100, { items: ATTEMPTS.slice(0, 5).map((a) => ({ kind: 'quiz', title: a.quiz_title, at: a.submitted_at })) }],
  [/^\/api\/review\/queue$/, 900, { items: CONCEPTS.slice(0, 3).map((c, i) => ({ id: `r${i}`, topic: c.concept_name, est_minutes: 5 })) }],
  [/^\/api\/review\/calendar$/, 900, { days: [] }],
  [/^\/api\/notifications\/unread-count$/, 600, { count: 2 }],
  [/^\/api\/notifications$/, 1000, { items: [] }],
  [/^\/api\/me\/preferences$/, 600, {}],
]
const unmatched = new Set()
async function routeLab(ctx) {
  await ctx.route(`${API}/**`, async (route) => {
    const u = new URL(route.request().url())
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors() })
    const hit = LAB.find(([re]) => re.test(u.pathname))
    if (!hit) unmatched.add(u.pathname)
    await new Promise((r) => setTimeout(r, hit ? hit[1] : 300))
    await route.fulfill({ status: 200, headers: { ...cors(), 'content-type': 'application/json', 'cache-control': 'no-store' }, body: JSON.stringify(hit ? hit[2] : {}) })
  })
}
const cors = () => ({ 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' })

async function newContext(browser) {
  const opts = { viewport: prof.viewport }
  if (target === 'prod') opts.storageState = arg
  const ctx = await browser.newContext(opts)
  if (target === 'lab') {
    await ctx.addInitScript(() => localStorage.setItem('memvid-token', 'lab-token'))
    await routeLab(ctx)
  }
  await ctx.addInitScript(INIT)
  return ctx
}
async function throttle(page) {
  if (!prof.net && !prof.cpu) return
  const cdp = await page.context().newCDPSession(page)
  if (prof.net) await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: prof.net.latency, downloadThroughput: prof.net.down, uploadThroughput: prof.net.up })
  if (prof.cpu) await cdp.send('Emulation.setCPUThrottlingRate', { rate: prof.cpu })
}
function trackApi(page) {
  const list = []
  page.on('requestfinished', async (q) => {
    if (!q.url().startsWith(API) || q.method() !== 'GET') return
    let bytes = 0
    try { bytes = (await q.sizes()).responseBodySize } catch { /* ignore */ }
    list.push({ path: new URL(q.url()).pathname + new URL(q.url()).search, bytes })
  })
  return list
}
async function waitDone(page) {
  await page.waitForFunction(() => window.__perf?.marks?.ready != null, null, { timeout: 30000 }).catch(() => {})
  await page.waitForTimeout(300)
}
async function collect(page, api) {
  const m = await page.evaluate(() => {
    const p = window.__perf
    const fcp = performance.getEntriesByName('first-contentful-paint')[0]?.startTime
    return { ...p.marks, FCP: fcp, LCP: p.lcp, CLS: p.cls, shifts: p.shifts }
  })
  // "first" = earliest data block, whichever selector got there first.
  const secs = Object.entries(m).filter(([k]) => !["shell", "ready", "FCP", "LCP", "CLS", "shifts"].includes(k)).map(([, v]) => v).filter((v) => v != null)
  if (secs.length) m.first = Math.min(...secs)
  const paths = api.map((a) => a.path)
  if (process.env.NAV_BENCH_SHIFTS) for (const s of m.shifts || []) console.error(`shift ${s}`)
  delete m.shifts
  if (process.env.NAV_BENCH_DUPS) { const seen = new Set(); for (const p of paths) { if (seen.has(p)) console.error(`dup ${p}`); seen.add(p) } }
  return { ...m, api: api.length, dup: paths.length - new Set(paths).size, kB: api.reduce((s, a) => s + a.bytes, 0) / 1024 }
}

async function direct(browser, path, ctxReuse) {
  const ctx = ctxReuse || await newContext(browser)
  const page = await ctx.newPage()
  await throttle(page)
  const api = trackApi(page)
  const spec = ROUTES[path]
  await page.addInitScript(WATCH, { spec, t0: 0 })
  await page.goto(BASE + path, { waitUntil: 'commit' })
  await waitDone(page)
  const out = await collect(page, api)
  await page.close()
  return { out, ctx }
}

async function spaGo(page, path) {
  return page.evaluate(({ path, spec }) => {
    const t0 = performance.now()
    window.history.pushState({}, '', path)
    window.dispatchEvent(new PopStateEvent('popstate', { state: {} }))
    window.__startWatch({ spec, t0 })
  }, { path, spec: ROUTES[path] })
}

async function returnTrip(browser, a, b) {
  const ctx = await newContext(browser)
  const page = await ctx.newPage()
  await throttle(page)
  await page.addInitScript(WATCH, { spec: ROUTES[a], t0: 0 })
  await page.addInitScript(`window.__startWatch = ${WATCH.toString()}`)
  await page.goto(BASE + a, { waitUntil: 'commit' })
  await waitDone(page)
  await spaGo(page, b)
  await waitDone(page)
  const api = trackApi(page)
  await spaGo(page, a)
  await waitDone(page)
  const out = await collect(page, api)
  await ctx.close()
  return { ...out, FCP: null, LCP: null } // paint metrics belong to the first load, not a SPA trip
}

const med = (xs) => {
  const v = xs.filter((x) => typeof x === 'number' && Number.isFinite(x)).sort((p, q) => p - q)
  return v.length ? v[Math.floor(v.length / 2)] : null
}
const COLS = ['shell', 'first', 'ready', 'FCP', 'LCP', 'CLS', 'api', 'dup', 'kB']
function report(label, samples, sectionNames) {
  const cols = [...COLS, ...sectionNames]
  const row = cols.map((c) => {
    const v = med(samples.map((s) => s[c]))
    if (v == null) return '-'
    return c === 'CLS' ? v.toFixed(3) : c === 'kB' ? v.toFixed(1) : Math.round(v)
  })
  console.log([label, ...row].join('\t'))
  return cols
}

const browser = await chromium.launch()
console.log(`# nav-bench target=${target} base=${BASE} profile=${PROFILE} runs=${RUNS} at=${new Date().toISOString()}`)
console.log(`# chromium ${browser.version()}; values are medians of ${RUNS} samples, ms unless noted`)
for (const [path, spec] of Object.entries(ROUTES)) {
  const secs = Object.keys(spec.sections)
  const cold = []
  const warm = []
  for (let i = 0; i < RUNS; i += 1) {
    const { out, ctx } = await direct(browser, path)
    cold.push(out)
    warm.push((await direct(browser, path, ctx)).out)
    await ctx.close()
  }
  console.log(['scenario', ...COLS, ...secs].join('\t'))
  report(`cold ${path}`, cold, secs)
  report(`warm ${path}`, warm, secs)
}
for (const [a, b] of RETURN_PAIRS) {
  const secs = Object.keys(ROUTES[a].sections)
  const s = []
  for (let i = 0; i < RUNS; i += 1) s.push(await returnTrip(browser, a, b))
  console.log(['scenario', ...COLS, ...secs].join('\t'))
  report(`return ${a} (via ${b})`, s, secs)
}
if (unmatched.size) console.log(`# lab: unmatched API paths answered {}: ${[...unmatched].join(', ')}`)
await browser.close()
