// Static server for A/B lab runs: gzip like the CDN, SPA fallback like render.yaml, and
// production's Cache-Control (HTML revalidated, assets cached), so two builds differ only by their files.
// Usage: node perf/serve.mjs <distDir> <port>
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname, join, normalize } from 'node:path'
import { gzipSync } from 'node:zlib'

const [, , dir, port] = process.argv
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.woff': 'font/woff', '.png': 'image/png', '.json': 'application/json' }
const cache = new Map()

createServer(async (req, res) => {
  let path = normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)).replace(/^([\\/])+/, '')
  let file = join(dir, path)
  let body
  try { body = await readFile(file) } catch {
    if (path.startsWith('assets')) { res.writeHead(404); return res.end() }
    file = join(dir, 'index.html'); body = await readFile(file)
  }
  const type = TYPES[extname(file)] || 'application/octet-stream'
  // Production (render.yaml): HTML revalidates on every load, hashed assets are long-lived.
  const headers = { 'Content-Type': type, 'Cache-Control': type.startsWith('text/html') ? 'public, max-age=0' : 'public, max-age=14400' }
  if (/gzip/.test(req.headers['accept-encoding'] || '') && /text|javascript|svg|json/.test(type)) {
    if (!cache.has(file)) cache.set(file, gzipSync(body))
    body = cache.get(file); headers['Content-Encoding'] = 'gzip'
  }
  res.writeHead(200, headers); res.end(body)
}).listen(Number(port))
