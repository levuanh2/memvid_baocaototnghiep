// Phase 2 (RAG_EVIDENCE_GATE=0 so the payload carries retrieval_trace): screenshots 02 and 04.
// The page is rendered from the live /query-status and /jobs/<id>/timeline answers.
import { test } from "@playwright/test";
import { API, FAST_Q, OUT, QUALITY_Q, load, pollJob, save, timeline } from "./common.mjs";
import path from "node:path";

function esc(s) {
  return String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
}

async function run(page, request, headers, sources, question, tag, file) {
  const r = await request.post(`${API}/query`, { headers, data: { q: question, sources } });
  const { job_id: jobId } = await r.json();
  const status = await pollJob(request, headers, jobId);
  const tl = await timeline(request, headers, jobId);
  save(`${tag}_trace_job.json`, { jobId, status, timeline: tl });
  const trace = status?.result?.payload?.retrieval_trace ?? null;
  const rows = (tl.events || []).map((e) => `<tr><td>${esc(e.node)}</td><td>${Math.round(e.duration_ms)} ms</td><td>${esc(JSON.stringify(e.metadata || {}))}</td></tr>`).join("");
  await page.setContent(`<!doctype html><meta charset="utf-8"><body style="font:14px/1.5 system-ui,sans-serif;margin:24px;color:#111">
    <div style="background:#7f1d1d;color:#fff;padding:8px 12px;border-radius:8px;font-weight:600">LOCAL DEMO · tài liệu giả · máy CI tạm, không phải production · RAG_EVIDENCE_GATE=0 để payload trả retrieval_trace</div>
    <h2 style="margin:16px 0 4px">${esc(tag === "02" ? "02 · Vết truy vấn FAST" : "04 · Vết truy vấn QUALITY")}</h2>
    <div>Câu hỏi: <b>${esc(question)}</b> · job <code>${esc(jobId)}</code> · trạng thái ${esc(status.status)}</div>
    <div style="display:flex;gap:24px;margin-top:12px">
      <div style="flex:1"><h3 style="margin:0 0 6px">retrieval_trace (GET /query-status/&lt;job&gt;)</h3>
        <pre style="background:#f3f4f6;padding:12px;border-radius:8px;font-size:13px">${esc(JSON.stringify(trace, null, 2))}</pre></div>
      <div style="flex:1"><h3 style="margin:0 0 6px">Dòng thời gian node (GET /jobs/&lt;job&gt;/timeline)</h3>
        <table style="border-collapse:collapse;font-size:12px" border="1" cellpadding="4">${rows}</table></div>
    </div></body>`);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.screenshot({ path: path.join(OUT, file), fullPage: true });
}

test("adaptive trace screenshots", async ({ page, request }) => {
  const { token } = load("session.json");
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const body = await (await request.get(`${API}/list-indexed`, { headers })).json();
  const sources = (body.sources || []).filter((s) => /demo_(csdl|mang)/.test(s.filename || "")).map((s) => s.video_stem);
  await run(page, request, headers, sources, FAST_Q, "02", "02_FAST_TRACE.png");
  await run(page, request, headers, sources, QUALITY_Q, "04", "04_QUALITY_TRACE.png");
});
