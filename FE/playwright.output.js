// Test output isolation (V9.3 Task 3). A Playwright run writes only under FE/test-results/
// (or QA_EVIDENCE_DIR), through evidenceDir() and artifactDir() below.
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

// Root for everything a run writes: FE/test-results (Playwright empties it at the start of every
// run), or QA_EVIDENCE_DIR when set, to keep a run's output (point it outside the repo).
const outputRoot = () => path.resolve(process.env.QA_EVIDENCE_DIR || path.join(FE, "test-results"));

function under(root, rel, allowRoot) {
  const dir = path.resolve(root, rel);
  if (!(inside(root, dir) || (allowRoot && dir === root))) throw new Error(`output path ${dir} is outside ${root}`);
  return dir;
}

// Evidence that docs/<rel> also keeps: <output root>/docs-evidence/<rel>, or docs/<rel> only with
// UPDATE_DOCS_EVIDENCE=1. Throws if <rel> resolves outside its root.
export function evidenceDir(rel) {
  return under(UPDATE_DOCS ? DOCS : path.join(outputRoot(), "docs-evidence"), rel, false);
}

// Other QA output (screenshots, measurements, downloaded exports): <output root>/qa-artifacts/<rel>.
export function artifactDir(rel = "") {
  return under(path.join(outputRoot(), "qa-artifacts"), rel, true);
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
