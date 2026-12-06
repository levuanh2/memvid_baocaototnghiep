// V9.3 Task 3: evidenceDir/artifactDir keep test output out of the repo unless opted in.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";

const FE = path.dirname(fileURLToPath(import.meta.url));

async function load(env) {
  vi.resetModules();
  for (const [k, v] of Object.entries(env)) vi.stubEnv(k, v);
  return import("./playwright.output.js");
}

afterEach(() => vi.unstubAllEnvs());

describe("evidenceDir", () => {
  it("defaults under FE/test-results, never docs/", async () => {
    const { evidenceDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "" });
    expect(evidenceDir("ui-ux-v4-1/evidence/w2-1")).toBe(path.join(FE, "test-results", "docs-evidence", "ui-ux-v4-1", "evidence", "w2-1"));
  });

  it("uses QA_EVIDENCE_DIR when set", async () => {
    const root = path.resolve(FE, "..", "..", "qa-out");
    const { evidenceDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: root });
    expect(evidenceDir("w2-1")).toBe(path.join(root, "docs-evidence", "w2-1"));
  });

  it("writes docs/ only with UPDATE_DOCS_EVIDENCE=1", async () => {
    const { evidenceDir } = await load({ UPDATE_DOCS_EVIDENCE: "1", QA_EVIDENCE_DIR: "" });
    expect(evidenceDir("ui-ux-v4-1/evidence/w2-1")).toBe(path.join(FE, "..", "docs", "ui-ux-v4-1", "evidence", "w2-1"));
  });

  it.each(["..", "../src", "../../BE", "", "."])("refuses %j, which is not inside its root", async (rel) => {
    for (const UPDATE_DOCS_EVIDENCE of ["", "1"]) {
      const { evidenceDir } = await load({ UPDATE_DOCS_EVIDENCE, QA_EVIDENCE_DIR: "" });
      expect(() => evidenceDir(rel)).toThrow(/is outside/);
    }
  });
});

describe("artifactDir", () => {
  it("defaults under FE/test-results/qa-artifacts, root allowed", async () => {
    const { artifactDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "" });
    expect(artifactDir("responsive")).toBe(path.join(FE, "test-results", "qa-artifacts", "responsive"));
    expect(artifactDir()).toBe(path.join(FE, "test-results", "qa-artifacts"));
  });

  it("follows QA_EVIDENCE_DIR and ignores the docs opt-in", async () => {
    const root = path.resolve(FE, "..", "..", "qa-out");
    const { artifactDir } = await load({ UPDATE_DOCS_EVIDENCE: "1", QA_EVIDENCE_DIR: root });
    expect(artifactDir("responsive")).toBe(path.join(root, "qa-artifacts", "responsive"));
  });

  it.each(["..", "../docs-evidence", "../../src"])("refuses %j", async (rel) => {
    const { artifactDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "" });
    expect(() => artifactDir(rel)).toThrow(/is outside/);
  });
});

describe("QA_EVIDENCE_DIR", () => {
  it("resolves a relative value against FE/, as the Python verifiers do", async () => {
    const { artifactDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "../../qa-out" });
    expect(artifactDir("x")).toBe(path.resolve(FE, "..", "..", "qa-out", "qa-artifacts", "x"));
  });

  it.each(["..", "../docs/tmp", "qa-artifacts", "src"])("refuses %j, inside the repo but outside FE/test-results", async (dir) => {
    const { artifactDir, evidenceDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: dir });
    expect(() => artifactDir("x")).toThrow(/QA_EVIDENCE_DIR/);
    expect(() => evidenceDir("x")).toThrow(/QA_EVIDENCE_DIR/);
  });

  it("accepts a directory under FE/test-results", async () => {
    const { artifactDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "test-results/keep" });
    expect(artifactDir("x")).toBe(path.join(FE, "test-results", "keep", "qa-artifacts", "x"));
  });
});

describe("path checks", () => {
  it("accepts a name that only starts with two dots", async () => {
    const { artifactDir } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "" });
    expect(artifactDir("..cache")).toBe(path.join(FE, "test-results", "qa-artifacts", "..cache"));
  });
});

describe("guardTrackedFiles", () => {
  it("fails on a new file that git would pick up, not only on tracked files", async () => {
    const { default: guard } = await load({ UPDATE_DOCS_EVIDENCE: "", QA_EVIDENCE_DIR: "" });
    const probe = path.join(FE, "zz-guard-probe.txt");
    const teardown = await guard();
    fs.writeFileSync(probe, "probe");
    try {
      await expect(teardown()).rejects.toThrow(/FE\/zz-guard-probe\.txt/);
    } finally {
      fs.unlinkSync(probe);
    }
  });
});
