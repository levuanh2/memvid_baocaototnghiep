// The Firefox/WebKit smoke verdict must fail on any failure that is not listed by exact test id.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { collect, verdict } from "./xb-smoke-verdict.mjs";
import { REQUIRED, WHEN_PRESENT } from "./fixture-smoke-specs.mjs";

const FE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const KNOWN = JSON.parse(readFileSync(path.join(FE, "e2e-fixture", "xb-known-failures.json"), "utf8"));
const LANDING = "keyboard order is header, then the hero actions";
// A synthetic listed defect: these cases must not depend on any real bug staying open, nor on
// the Firefox list being non-empty (Codex #252 P3).
const FF = { browser: "firefox", bug: "TEST-KNOWN", test: "e2e-fixture/known-defect.spec.js › a listed failure", note: "synthetic" };
const [FF_FILE, FF_TITLE] = FF.test.replace("e2e-fixture/", "").split(" › ");
const WITH_FF = [...KNOWN, FF];

// Shape of Playwright's JSON reporter: file suite -> (describe suites) -> specs -> tests per project.
const report = (rows) => ({
  suites: [...new Set(rows.map((r) => r.file))].map((file) => ({
    title: file, file,
    specs: rows.filter((r) => r.file === file && !r.describe).map((r) => ({ title: r.title, file, tests: [{ projectName: r.project, status: r.status, expectedStatus: r.expectedStatus ?? "passed" }] })),
    suites: rows.filter((r) => r.file === file && r.describe).map((r) => ({ title: r.describe, file, specs: [{ title: r.title, file, tests: [{ projectName: r.project, status: r.status, expectedStatus: r.expectedStatus ?? "passed" }] }] })),
  })),
});
const row = (title, status, project = "firefox", file = "landing-v6.spec.js", describe) => ({ title, status, project, file, describe });

describe("xb smoke verdict", () => {
  it("builds ids from file and describe titles", () => {
    const ids = collect(report([row("a", "expected"), row("b", "expected", "firefox", "x.spec.js", "group")])).map((t) => t.id);
    expect(ids).toEqual(["e2e-fixture/landing-v6.spec.js › a", "e2e-fixture/x.spec.js › group › b"]);
  });

  it("passes when every failure is a listed open defect, and still prints it", () => {
    const r = verdict(report([row(FF_TITLE, "unexpected", "firefox", FF_FILE), row("other", "expected")]), "firefox", WITH_FF);
    expect(r.ok).toBe(true);
    expect(r.lines.some((l) => l.startsWith(`KNOWN ${FF.bug}`))).toBe(true);
  });

  it("fails on an unlisted failure, on a flaky test and on another engine's entry", () => {
    expect(verdict(report([row("other", "unexpected")]), "firefox", KNOWN).ok).toBe(false);
    expect(verdict(report([row("other", "flaky")]), "firefox", KNOWN).ok).toBe(false);
    // A WebKit-only listed defect must not excuse the same test failing on Firefox. Synthetic, so
    // the case does not break when a real WebKit entry is fixed and removed (V9.5 #258: XB-8).
    const WK = { browser: "webkit", bug: "TEST-WK", test: "e2e-fixture/wk-only.spec.js › a webkit-only failure", note: "synthetic" };
    const [wkFile, wkTitle] = WK.test.replace("e2e-fixture/", "").split(" › ");
    expect(verdict(report([row(wkTitle, "unexpected", "webkit", wkFile)]), "webkit", [...KNOWN, WK]).ok).toBe(true);
    expect(verdict(report([row(wkTitle, "unexpected", "firefox", wkFile)]), "firefox", [...KNOWN, WK]).ok).toBe(false);
  });

  it("fails when the report has no tests for the engine", () => {
    expect(verdict(report([row("a", "expected", "chromium")]), "firefox", KNOWN).ok).toBe(false);
    expect(verdict({ suites: [] }, "webkit", KNOWN).ok).toBe(false);
  });

  it("reports a listed test that now passes", () => {
    const r = verdict(report([row(FF_TITLE, "expected", "firefox", FF_FILE)]), "firefox", WITH_FF);
    expect(r.ok).toBe(true);
    expect(r.lines.some((l) => l.startsWith(`FIXED? ${FF.bug}`))).toBe(true);
  });

  it("every entry names a smoke spec, a known engine and a bug id", () => {
    const smoke = new Set([...REQUIRED, ...WHEN_PRESENT]);
    for (const k of KNOWN) {
      expect(["firefox", "webkit"]).toContain(k.browser);
      expect(k.bug).toMatch(/^[A-Z0-9]+-[A-Z0-9]+$/);
      expect(smoke.has(k.test.split(" › ")[0])).toBe(true);
    }
  });

  // Codex/agy #242 P1: an incomplete or broken run must never read as green.
  it("fails when nothing actually ran: all skipped, or only an explicit test.skip", () => {
    expect(verdict(report([row("a", "skipped"), row("b", "skipped")]), "firefox", KNOWN).ok).toBe(false);
    const onlyExplicit = report([{ ...row("a", "skipped"), expectedStatus: "skipped" }]);
    expect(verdict(onlyExplicit, "firefox", KNOWN).ok).toBe(false);
  });

  it("fails on runner-level errors even when the tests that ran passed", () => {
    const r = report([row("other", "expected")]);
    r.errors = [{ message: "Error: Cannot find module './gone.js'" }];
    expect(verdict(r, "firefox", KNOWN).ok).toBe(false);
  });

  it("fails on an interrupted (unexpectedly skipped) test or an unknown status, but not on an explicit test.skip", () => {
    expect(verdict(report([row("a", "expected"), row("b", "skipped")]), "firefox", KNOWN).ok).toBe(false);
    expect(verdict(report([row("a", "expected"), row("b", "weird")]), "firefox", KNOWN).ok).toBe(false);
    expect(verdict(report([row("a", "expected"), { ...row("b", "skipped"), expectedStatus: "skipped" }]), "firefox", KNOWN).ok).toBe(true);
  });

  it("fails when a smoke spec produced no test for the engine", () => {
    const r = report([row("a", "expected", "firefox", "landing-v6.spec.js")]);
    expect(verdict(r, "firefox", KNOWN, ["e2e-fixture/landing-v6.spec.js"]).ok).toBe(true);
    expect(verdict(r, "firefox", KNOWN, ["e2e-fixture/landing-v6.spec.js", "e2e-fixture/mode-hint.spec.js"]).ok).toBe(false);
  });

  it("A11Y-3 is fixed: a Firefox failure of the landing keyboard-order test is no longer excused", () => {
    expect(verdict(report([row(LANDING, "unexpected")]), "firefox", KNOWN).ok).toBe(false);
  });
});
