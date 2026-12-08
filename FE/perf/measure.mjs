// Lab page-load measurement (Chromium via Playwright + CDP). Not real-user data.
// Usage: node perf/measure.mjs <baseUrl> <runs> <profile> <path...>
//   profile: desktop | slow4g   (slow4g = 150 ms RTT, 1.6 Mbps down, 750 kbps up, CPU x4,
//   the Lighthouse mobile preset; desktop = no throttling)
// Per path and run: a COLD load in a fresh context, then a WARM reload in the same context.
// Prints one JSON line per sample; summarize with perf/summarize.mjs.
import { chromium } from '@playwright/test'

const [, , baseUrl, runsArg = '5', profile = 'slow4g', ...paths] = process.argv
const runs = Number(runsArg)
const NET = { offline: false, latency: 150, downloadThroughput: (1.6 * 1024 * 1024) / 8, uploadThroughput: (750 * 1024) / 8 }

const collect = () => new Promise((resolve) => {
  let lcp = 0, cls = 0
  new PerformanceObserver((l) => { for (const e of l.getEntries()) lcp = e.renderTime || e.loadTime || e.startTime }).observe({ type: 'largest-contentful-paint', buffered: true })
  new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) cls += e.value }).observe({ type: 'layout-shift', buffered: true })
  setTimeout(() => {
    const nav = performance.getEntriesByType('navigation')[0]
    const fcp = performance.getEntriesByName('first-contentful-paint')[0]
    const res = performance.getEntriesByType('resource')
    const all = [nav, ...res]
    resolve({
      ttfb: nav.responseStart, fcp: fcp ? fcp.startTime : null, lcp, cls,
      dcl: nav.domContentLoadedEventEnd, load: nav.loadEventEnd,
      requests: all.length,
      transferKB: all.reduce((s, e) => s + (e.transferSize || 0), 0) / 1024,
      jsKB: res.filter((e) => e.name.endsWith('.js')).reduce((s, e) => s + (e.transferSize || 0), 0) / 1024,
      fromCache: res.filter((e) => e.transferSize === 0 && e.decodedBodySize > 0).length,
    })
  }, 1500)
})

async function load(page, url) {
  await page.goto(url, { waitUntil: 'networkidle', timeout: 120000 })
  return page.evaluate(collect)
}

const browser = await chromium.launch()
for (const path of paths) {
  for (let i = 0; i < runs; i++) {
    const ctx = await browser.newContext({ viewport: profile === 'slow4g' ? { width: 390, height: 844 } : { width: 1440, height: 900 } })
    const page = await ctx.newPage()
    const cdp = await ctx.newCDPSession(page)
    await cdp.send('Network.enable')
    if (profile === 'slow4g') {
      await cdp.send('Network.emulateNetworkConditions', NET)
      await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 })
    }
    const url = baseUrl.replace(/\/$/, '') + path
    const cold = await load(page, url)
    console.log(JSON.stringify({ path, profile, cache: 'cold', run: i, ...cold }))
    const warm = await load(page, url)
    console.log(JSON.stringify({ path, profile, cache: 'warm', run: i, ...warm }))
    await ctx.close()
  }
}
await browser.close()
