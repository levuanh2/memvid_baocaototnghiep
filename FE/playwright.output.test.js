// V9.3 Task 3: evidenceDir/artifactDir keep test output out of the repo unless opted in.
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
