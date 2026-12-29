// R6 fixture only: bind inert locators to an already checked citation list and manifest.
const LOCATOR_VERSION = "study-citation-locators-fixture-v2";
const MANIFEST_VERSION = "study-checked-manifest-fixture-v2";
const MAX_LOCATORS = 32;
const MAX_MANIFEST_ROWS = 256;
const TRIPLE = ["documentId", "chunkId", "documentVersion"];

function exactKeys(value, fields) {
  if (!value || typeof value !== "object") return false;
  const proto = Object.getPrototypeOf(value);
  return (proto === Object.prototype || proto === null) &&
    Reflect.ownKeys(value).length === fields.length &&
    fields.every(key => Object.hasOwn(value, key));
}

// The v2 producer checks these code points only at the two identifier boundaries.
const forbiddenEdge = /[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]/u;

// Reuse the identifier edge set to recognize wholly blank v2 answers without rewriting them.
const blankAnswer = new RegExp(`^(?:${forbiddenEdge.source})*$`, "u");

function id(value) {
  return typeof value === "string" && value.length > 0 && value.length <= 512 && [...value].length <= 256 &&
    !forbiddenEdge.test(value[0]) && !forbiddenEdge.test(value.at(-1));
}

function displayId(value) {
  return typeof value === "string" && /^[0-9]{1,12}$/.test(value);
}

function key(...parts) {
  return JSON.stringify(parts);
}

/**
 * The caller supplies separately checked inputs: checkedCitations is the result of
 * the unchanged frontend's checkedAnswerCitations(payload), and manifest is the
 * candidate evidence snapshot, never sourced from answer payload or model text.
 * This fixture performs only exact identifier binding. It does not authorize,
 * verify chunk contents or claims, resolve links, render, or replace legacy output.
 */
export function projectCheckedCitationLocatorsV2(payload, { checkedCitations, manifest } = {}) {
  const fallback = { locators: [], semanticSupport: "unknown" };
  if (payload?.evidence_status !== "VERIFIED_PROVENANCE" ||
      payload?.answer_render_mode !== "checked_plaintext_v2" ||
      typeof payload.answer !== "string" || blankAnswer.test(payload.answer)) return fallback;

  const ext = payload.answer_citation_locators;
  if (!exactKeys(ext, ["version", "locators"]) || ext.version !== LOCATOR_VERSION ||
      !Array.isArray(ext.locators) || ext.locators.length === 0 ||
      ext.locators.length > MAX_LOCATORS || !Array.isArray(checkedCitations) ||
      ext.locators.length !== checkedCitations.length ||
      !exactKeys(manifest, ["version", "rows"]) || manifest.version !== MANIFEST_VERSION ||
      !Array.isArray(manifest.rows) || manifest.rows.length === 0 ||
      manifest.rows.length > MAX_MANIFEST_ROWS) return fallback;

  const byLegacy = new Map();
  const documentChunks = new Set();
  const documentVersions = new Map();
  for (const row of manifest.rows) {
    if (!exactKeys(row, ["stem", "displayChunkId", ...TRIPLE]) || !id(row.stem) || !displayId(row.displayChunkId) ||
        !TRIPLE.every(name => id(row[name]))) return fallback;
    const { stem, documentId, chunkId, documentVersion } = row;
    const legacy = key(stem, row.displayChunkId);
    const physical = key(documentId, chunkId);
    if (byLegacy.has(legacy) || documentChunks.has(physical) ||
        (documentVersions.has(documentId) && documentVersions.get(documentId) !== documentVersion)) {
      return fallback;
    }
    byLegacy.set(legacy, row);
    documentChunks.add(physical);
    documentVersions.set(documentId, documentVersion);
  }

  const locators = [];
  const seen = new Set();
  for (let i = 0; i < ext.locators.length; i += 1) {
    const citation = checkedCitations[i];
    const locator = ext.locators[i];
    if (!exactKeys(citation, ["stem", "chunkId"]) || !id(citation.stem) || !displayId(citation.chunkId) ||
        !exactKeys(locator, TRIPLE) || !TRIPLE.every(name => id(locator[name]))) return fallback;
    const legacy = key(citation.stem, citation.chunkId);
    const checked = byLegacy.get(legacy);
    if (seen.has(legacy) || !checked || !TRIPLE.every(name => locator[name] === checked[name])) {
      return fallback;
    }
    seen.add(legacy);
    const { documentId, chunkId, documentVersion } = checked;
    locators.push({ documentId, chunkId, documentVersion });
  }
  return { locators, semanticSupport: "unknown" };
}
