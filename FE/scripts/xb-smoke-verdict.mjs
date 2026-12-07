// Verdict for the Firefox / WebKit fixture-smoke CI jobs (V9.3 PROC-2).
// Usage: node scripts/xb-smoke-verdict.mjs <playwright-json-report> <firefox|webkit> [spec ...]
//
// Every smoke spec RUNS on the engine; nothing is skipped or hidden. The job fails on any failed
// or flaky test that is not listed, by exact browser + file + title, in xb-known-failures.json.
// A listed test is an OPEN defect with a bug id, not an accepted one: it stays in the V9.3 open
// issues until fixed, and the run prints it every time. A listed test that now passes is reported
// so the entry gets removed. The run also fails when it is incomplete: runner-level errors in the
// report, a test that did not run (interrupted / unexpectedly skipped) or has an unknown status,
// no executed test at all, or a given smoke spec with no test for the engine.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const FE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// Playwright's JSON report gives `file` relative to testDir (e2e-fixture/); ids keep that prefix.
export const testId = (file, titles) => `e2e-fixture/${file.replaceAll("\\", "/").replace(/^.*?e2e-fixture\//, "")} › ${titles.join(" › ")}`;

/** [{ id, project, status, expectedStatus }] from a Playwright JSON report. */
export function collect(report) {
  const out = [];
  const walk = (suite, titles, file) => {
    const f = suite.file || file;
    const t = suite.title && suite.title !== f && !f?.endsWith(suite.title) ? [...titles, suite.title] : titles;
    for (const spec of suite.specs || []) {
      for (const test of spec.tests || []) out.push({ id: testId(spec.file || f, [...t, spec.title]), project: test.projectName, status: test.status, expectedStatus: test.expectedStatus });
    }
    for (const child of suite.suites || []) walk(child, t, f);
  };
  for (const suite of report.suites || []) walk(suite, [], suite.file);
  return out;
}

const STATUSES = new Set(["expected", "unexpected", "flaky", "skipped"]);

/** { ok, lines } — `known` is the parsed xb-known-failures.json; `specs` the smoke specs that must each run. */
export function verdict(report, browser, known, specs = []) {
  const tests = collect(report).filter((t) => t.project === browser);
  const listed = new Map(known.filter((k) => k.browser === browser).map((k) => [k.test, k]));
  const bad = tests.filter((t) => t.status === "unexpected" || t.status === "flaky");
  const executed = tests.filter((t) => t.status !== "skipped");
  const lines = [`${browser}: ${tests.length} tests, ${executed.length} executed, ${bad.length} failed or flaky`];
  const problems = [];
  for (const t of bad) {
    const k = listed.get(t.id);
    if (k) lines.push(`KNOWN ${k.bug} (open, not accepted): ${t.id} [${t.status}]`);
    else problems.push(`FAIL new ${t.status}: ${t.id}`);
  }
  for (const t of tests) {
    if (!STATUSES.has(t.status)) problems.push(`FAIL unknown status ${t.status}: ${t.id}`);
    else if (t.status === "skipped" && t.expectedStatus !== "skipped") problems.push(`FAIL did not run (interrupted or skipped): ${t.id}`);
    if (listed.has(t.id) && t.status === "expected") lines.push(`FIXED? ${listed.get(t.id).bug} passed: ${t.id} -- remove it from xb-known-failures.json`);
  }
  for (const e of report.errors || []) problems.push(`FAIL runner error: ${String(e.message || e).split("\n")[0]}`);
  if (!executed.length) problems.push(`FAIL no executed ${browser} tests in the report`);
  for (const spec of specs) {
    const prefix = `e2e-fixture/${spec.replaceAll("\\", "/").replace(/^.*?e2e-fixture\//, "")} › `;
    if (!tests.some((t) => t.id.startsWith(prefix))) problems.push(`FAIL smoke spec produced no ${browser} test: ${spec}`);
  }
  lines.push(...problems);
  const ok = problems.length === 0;
  lines.push(ok ? "No new failures." : `${problems.length} problem(s): ${browser} fixture smoke is not satisfied.`);
  return { ok, lines };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [reportPath, browser, ...specs] = process.argv.slice(2);
  const known = JSON.parse(readFileSync(path.join(FE, "e2e-fixture", "xb-known-failures.json"), "utf8"));
  const { ok, lines } = verdict(JSON.parse(readFileSync(reportPath, "utf8")), browser, known, specs);
  for (const l of lines) console.log(l.startsWith("FAIL") ? `::error::${l}` : l.startsWith("KNOWN") || l.startsWith("FIXED") ? `::warning::${l}` : l);
  process.exit(ok ? 0 : 1);
}
