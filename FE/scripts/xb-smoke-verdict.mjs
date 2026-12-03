// Verdict for the Firefox / WebKit fixture-smoke CI jobs (V9.3 PROC-2).
// Usage: node scripts/xb-smoke-verdict.mjs <playwright-json-report> <firefox|webkit>
//
// Every smoke spec RUNS on the engine; nothing is skipped or hidden. The job fails on any failed
// or flaky test that is not listed, by exact browser + file + title, in xb-known-failures.json.
// A listed test is an OPEN defect with a bug id, not an accepted one: it stays in the V9.3 open
// issues until fixed, and the run prints it every time. A listed test that now passes is reported
// so the entry gets removed. No tests at all is a failure.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const FE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// Playwright's JSON report gives `file` relative to testDir (e2e-fixture/); ids keep that prefix.
export const testId = (file, titles) => `e2e-fixture/${file.replaceAll("\\", "/").replace(/^.*?e2e-fixture\//, "")} › ${titles.join(" › ")}`;

/** [{ id, project, status }] from a Playwright JSON report. */
export function collect(report) {
  const out = [];
  const walk = (suite, titles, file) => {
    const f = suite.file || file;
    const t = suite.title && suite.title !== f && !f?.endsWith(suite.title) ? [...titles, suite.title] : titles;
    for (const spec of suite.specs || []) {
      for (const test of spec.tests || []) out.push({ id: testId(spec.file || f, [...t, spec.title]), project: test.projectName, status: test.status });
    }
    for (const child of suite.suites || []) walk(child, t, f);
  };
  for (const suite of report.suites || []) walk(suite, [], suite.file);
  return out;
}

/** { ok, lines } — `known` is the parsed xb-known-failures.json. */
export function verdict(report, browser, known) {
  const tests = collect(report).filter((t) => t.project === browser);
  const listed = new Map(known.filter((k) => k.browser === browser).map((k) => [k.test, k]));
  const bad = tests.filter((t) => t.status === "unexpected" || t.status === "flaky");
  const lines = [`${browser}: ${tests.length} tests, ${bad.length} failed or flaky`];
  const fresh = bad.filter((t) => !listed.has(t.id));
  for (const t of bad) {
    const k = listed.get(t.id);
    lines.push(k ? `KNOWN ${k.bug} (open, not accepted): ${t.id} [${t.status}]` : `FAIL new ${t.status}: ${t.id}`);
  }
  for (const t of tests) if (listed.has(t.id) && t.status === "expected") lines.push(`FIXED? ${listed.get(t.id).bug} passed: ${t.id} -- remove it from xb-known-failures.json`);
  if (!tests.length) lines.push(`FAIL no ${browser} tests in the report`);
  const ok = tests.length > 0 && fresh.length === 0;
  lines.push(ok ? "No new failures." : `${fresh.length || "no tests"}: ${browser} fixture smoke is not satisfied.`);
  return { ok, lines };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [reportPath, browser] = process.argv.slice(2);
  const known = JSON.parse(readFileSync(path.join(FE, "e2e-fixture", "xb-known-failures.json"), "utf8"));
  const { ok, lines } = verdict(JSON.parse(readFileSync(reportPath, "utf8")), browser, known);
  for (const l of lines) console.log(l.startsWith("FAIL") ? `::error::${l}` : l.startsWith("KNOWN") || l.startsWith("FIXED") ? `::warning::${l}` : l);
  process.exit(ok ? 0 : 1);
}
