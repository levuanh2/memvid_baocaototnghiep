// Test output isolation (V9.3 Task 3). A Playwright run writes only under FE/test-results/.
// The screenshots committed in docs/ are refreshed only on explicit opt-in:
//   UPDATE_DOCS_EVIDENCE=1 npx playwright test ...
// Keep a run's evidence across runs: QA_EVIDENCE_DIR=<dir outside the repo> npx playwright test ...
// Default export is a globalSetup guard: it fails the run if any git-tracked file was written,
// so a spec that writes into the repo is caught the first time it runs, not at review.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const FE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(FE, "..");
const DOCS = path.join(REPO, "docs");
const UPDATE_DOCS = process.env.UPDATE_DOCS_EVIDENCE === "1";

const inside = (root, p) => {
  const rel = path.relative(root, p);
  return rel !== "" && !rel.startsWith("..") && !path.isAbsolute(rel);
};

// Directory for evidence that docs/<rel> also keeps. Default FE/test-results/docs-evidence/<rel>,
// which Playwright empties at the start of every run: to keep a run's evidence, point
// QA_EVIDENCE_DIR at a directory outside the repo. docs/<rel> only with UPDATE_DOCS_EVIDENCE=1.
// Throws if <rel> resolves outside its root.
export function evidenceDir(rel) {
  const root = UPDATE_DOCS
    ? DOCS
    : path.resolve(process.env.QA_EVIDENCE_DIR || path.join(FE, "test-results", "docs-evidence"));
  const dir = path.resolve(root, rel);
  if (!inside(root, dir)) throw new Error(`evidence path ${dir} is outside ${root}`);
  return dir;
}

// ponytail: mtime of every tracked file, a few thousand stats; hash contents if mtime ever lies.
function trackedMtimes() {
  const files = execFileSync("git", ["ls-files", "-z"], { cwd: REPO, encoding: "utf8", maxBuffer: 64 << 20 })
    .split("\0")
    .filter(Boolean);
  const stamps = new Map();
  for (const file of files) {
    let stamp = null;
    try { stamp = fs.statSync(path.join(REPO, file)).mtimeMs; } catch { /* deleted in the working tree */ }
    stamps.set(file, stamp);
  }
  return stamps;
}

export default async function guardTrackedFiles() {
  const before = trackedMtimes();
  return async () => {
    const touched = [...trackedMtimes()]
      .filter(([file, stamp]) => stamp !== before.get(file))
      .filter(([file]) => !(UPDATE_DOCS && inside(DOCS, path.join(REPO, file))))
      .map(([file]) => file);
    if (touched.length) {
      throw new Error(
        `This run wrote ${touched.length} git-tracked file(s). Write test output under FE/test-results/ ` +
        `(evidenceDir in playwright.output.js); refresh docs/ only with UPDATE_DOCS_EVIDENCE=1.\n  ` +
        touched.slice(0, 20).join("\n  "),
      );
    }
  };
}
