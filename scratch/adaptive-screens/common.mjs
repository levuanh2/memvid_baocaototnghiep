// Scratch helpers. Real backend, real models, fake demo documents only.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const OUT = process.env.SHOT_DIR || path.join(HERE, "out");
export const API = "http://127.0.0.1:8080";
export const DOCS = ["demo_csdl.md", "demo_mang.md"].map((f) => path.join(HERE, "docs", f));
export const FAST_Q = "Khóa chính là gì?";
export const QUALITY_Q = "So sánh giao thức TCP và UDP";
fs.mkdirSync(OUT, { recursive: true });

export function save(name, data) {
  fs.writeFileSync(path.join(OUT, name), JSON.stringify(data, null, 2));
}

export function load(name) {
  return JSON.parse(fs.readFileSync(path.join(OUT, name), "utf8"));
}

export async function pollJob(request, headers, jobId, timeoutMs = 10 * 60_000) {
  const end = Date.now() + timeoutMs;
  for (;;) {
    const r = await request.get(`${API}/query-status/${jobId}`, { headers });
    const body = await r.json();
    if (!["running", "queued", "pending", "processing"].includes(body.status)) return body;
    if (Date.now() > end) throw new Error(`job ${jobId} still ${body.status}`);
    await new Promise((res) => setTimeout(res, 2000));
  }
}

export async function timeline(request, headers, jobId) {
  const r = await request.get(`${API}/jobs/${jobId}/timeline`, { headers });
  return r.json();
}

export async function banner(page, lines) {
  await page.evaluate((text) => {
    const el = document.createElement("div");
    el.setAttribute("data-demo-banner", "1");
    el.textContent = text;
    Object.assign(el.style, {
      position: "fixed", right: "12px", bottom: "12px", zIndex: 2147483647,
      background: "rgba(127,29,29,0.92)", color: "#fff", font: "600 12px/1.45 system-ui, sans-serif",
      padding: "8px 12px", borderRadius: "8px", whiteSpace: "pre", pointerEvents: "none",
    });
    document.body.appendChild(el);
  }, lines.join("\n"));
}
