// Phase 1 (RAG_EVIDENCE_GATE=1, the M1 pin): screenshots 01 and 03 of the real chat UI.
import { expect, test } from "@playwright/test";
import { API, DOCS, FAST_Q, OUT, QUALITY_Q, banner, pollJob, save, timeline } from "./common.mjs";
import path from "node:path";
import fs from "node:fs";

const LABEL = [
  "LOCAL DEMO · tài liệu giả · máy CI tạm, không phải production",
  "RAG_EVIDENCE_GATE=1 · ADAPTIVE_RETRIEVAL_ENABLED=1 · LLM Qwen2.5-1.5B (Ollama, CPU)",
];

async function ask(page, request, headers, question) {
  const posted = page.waitForResponse((r) => r.url().endsWith("/query") && r.request().method() === "POST");
  await page.getByLabel("Câu hỏi cho tài liệu đã chọn").fill(question);
  await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
  const { job_id: jobId } = await (await posted).json();
  const status = await pollJob(request, headers, jobId);
  // Let the UI finish rendering the streamed result.
  await expect(page.getByLabel("Câu hỏi cho tài liệu đã chọn")).not.toHaveAttribute("placeholder", "Đang chờ phản hồi…", { timeout: 120_000 });
  await page.waitForTimeout(1500);
  return { jobId, status, timeline: await timeline(request, headers, jobId) };
}

test("adaptive UI screenshots", async ({ page, request }) => {
  const id = Date.now();
  const user = { email: `demo-${id}@example.test`, password: "Demo-local-password-1" };
  await page.goto("/register");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(user.password);
  await page.getByLabel("Nhập lại mật khẩu").fill(user.password);
  await page.getByRole("button", { name: "Tạo tài khoản" }).click();
  await page.waitForURL(/\/app|\/onboarding/, { timeout: 60_000 });
  const token = await page.evaluate(() => localStorage.getItem("memvid-token"));
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  save("session.json", { token });

  // Upload through the real backend API with this user's token (the chat UI is what we capture).
  // One document at a time, so the two ingests never load the embedder in parallel.
  const docIds = [];
  for (const [i, doc] of DOCS.entries()) {
    const r = await request.post(`${API}/api/documents/upload`, {
      headers,
      multipart: { file: { name: path.basename(doc), mimeType: "text/markdown", buffer: fs.readFileSync(doc) } },
    });
    console.log("upload", path.basename(doc), r.status());
    expect(r.ok()).toBeTruthy();
    docIds.push((await r.json()).document_id);
    await expect.poll(async () => {
      const body = await (await request.get(`${API}/list-indexed`, { headers })).json();
      return (body.sources || []).filter((s) => /demo_(csdl|mang)/.test(s.filename || "") && s.can_query).length;
    }, { timeout: 10 * 60_000, intervals: [5000] }).toBe(i + 1);
  }
  console.log("token present:", Boolean(token));
  // Attempt 2: can_query turns true at index_ready, before the background memory-tree build
  // ends; that build changes the data version and attempt 1's first question got
  // STALE_EVIDENCE. Wait until every document reports its memory tree ready.
  const treeLog = [];
  await expect.poll(async () => {
    const states = [];
    for (const id of docIds) {
      const st = await (await request.get(`${API}/sources/${id}/status`, { headers: { ...headers, Connection: "close" } })).json();
      states.push([st.status, st.substatus]);
    }
    treeLog.push({ t: new Date().toISOString(), states });
    console.log("tree", JSON.stringify(states));
    return states.every(([status, sub]) => status === "ready" || sub === "memory_tree_ready");
  }, { timeout: 15 * 60_000, intervals: [10_000] }).toBe(true);
  save("ingest_wait_log.json", treeLog);
  await page.waitForTimeout(30_000);

  await page.goto("/app");
  await page.getByText(/demo_csdl/i).first().waitFor({ state: "visible", timeout: 30_000 });
  const selectAll = page.locator('input[type="checkbox"]').first();
  if (!(await selectAll.isChecked())) await selectAll.check();

  let fast = await ask(page, request, headers, FAST_Q);
  const attempts = [fast];
  if (fast.status?.result?.payload?.evidence_status === "STALE_EVIDENCE") {
    console.log("FAST attempt 1 STALE_EVIDENCE; asking once more, both attempts are saved");
    fast = await ask(page, request, headers, FAST_Q);
    attempts.push(fast);
  }
  save("01_fast_ui_job.json", { attempts });
  await banner(page, [...LABEL, `Câu hỏi FAST: "${FAST_Q}" · job ${fast.jobId}`]);
  await page.screenshot({ path: path.join(OUT, "01_FAST_QUERY.png") });
  await page.evaluate(() => document.querySelectorAll("[data-demo-banner]").forEach((e) => e.remove()));

  const quality = await ask(page, request, headers, QUALITY_Q);
  save("03_quality_ui_job.json", quality);
  await banner(page, [...LABEL, `Câu hỏi QUALITY: "${QUALITY_Q}" · job ${quality.jobId}`]);
  await page.screenshot({ path: path.join(OUT, "03_QUALITY_QUERY.png") });
});
