import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { checkedAnswerCitations, pickQueryDisplayText } from "../../../../../FE/src/utils/queryText.js";
import { projectCheckedCitationLocatorsV2 } from "./citation-locators-v2.mjs";

// Hand-authored offline JSON vector for the consumer. Producer serialization is tested separately.
const payload = JSON.parse(`{
  "evidence_status": "VERIFIED_PROVENANCE",
  "answer_render_mode": "checked_plaintext_v2",
  "answer": "Bản nháp kiểm tra.",
  "answer_citations": [{"stem":"đề-cương","chunk_id":"5"},{"stem":"bản-nháp","chunk_id":"08"}],
  "answer_citation_locators": {
    "version":"study-citation-locators-fixture-v2",
    "locators":[
      {"documentId":"fixture-doc","chunkId":"chunk:opaque-a","documentVersion":"rev1"},
      {"documentId":"fixture-doc","chunkId":"chunk:opaque-b","documentVersion":"rev1"}
    ]
  }
}`);
const manifest = {
  version: "study-checked-manifest-fixture-v2",
  rows: [
    { stem: "bản-nháp", displayChunkId: "08", documentId: "fixture-doc", chunkId: "chunk:opaque-b", documentVersion: "rev1" },
    { stem: "đề-cương", displayChunkId: "5", documentId: "fixture-doc", chunkId: "chunk:opaque-a", documentVersion: "rev1" },
  ],
};

function check(p, m, expected) {
  const before = structuredClone({ p, m });
  const checkedCitations = checkedAnswerCitations(p);
  const legacy = structuredClone(checkedCitations);
  const answer = pickQueryDisplayText({ payload: p });
  assert.deepEqual(projectCheckedCitationLocatorsV2(p, { checkedCitations, manifest: m }),
    { locators: expected, semanticSupport: "unknown" });
  assert.deepEqual({ p, m }, before);
  assert.deepEqual(checkedCitations, legacy);
  assert.equal(pickQueryDisplayText({ payload: p }), answer);
}

test("joins independently ordered manifest rows to the exact checked display tuples", () => {
  assert.deepEqual(checkedAnswerCitations(payload), [
    { stem: "đề-cương", chunkId: "5" }, { stem: "bản-nháp", chunkId: "08" },
  ]);
  check(payload, manifest, payload.answer_citation_locators.locators);
});

for (const [name, change] of [
  ["missing manifest row", (p, m) => m.rows.pop()],
  ["duplicate checked tuple in manifest", (p, m) => m.rows.push({ ...m.rows[0], chunkId: "other" })],
  ["duplicate physical chunk in manifest", (p, m) => m.rows.push({ ...m.rows[0], stem: "other" })],
  ["inconsistent version in manifest", (p, m) => { m.rows[0].documentVersion = "rev2"; }],
  ["stale locator", p => { p.answer_citation_locators.locators[1].documentVersion = "rev0"; }],
  ["out-of-order locators", p => p.answer_citation_locators.locators.reverse()],
  ["duplicate locator", p => { p.answer_citation_locators.locators[1] = p.answer_citation_locators.locators[0]; }],
  ["missing envelope", p => { delete p.answer_citation_locators; }],
  ["unknown manifest version", (p, m) => { m.version = "other"; }],
  ["unknown envelope version", p => { p.answer_citation_locators.version = "other"; }],
  ["source unit on locator", p => { p.answer_citation_locators.locators[0].sourceUnit = "unused"; }],
  ["extra manifest field", (p, m) => { m.rows[0].sourceUnit = "unused"; }],
  ["display ID with 13 digits", (p, m) => { m.rows[0].displayChunkId = "1234567890123"; }],
  ["nonexact display ID", (p, m) => { m.rows[0].displayChunkId = "8"; }],
]) {
  test(name, () => {
    const p = structuredClone(payload);
    const m = structuredClone(manifest);
    change(p, m);
    check(p, m, []);
  });
}

test("counts Unicode code points for stems and physical identifiers", () => {
  for (const size of [256, 257]) {
    const p = structuredClone(payload);
    const m = structuredClone(manifest);
    const value = "📖".repeat(size);
    p.answer_citations[0].stem = m.rows[1].stem = value;
    p.answer_citation_locators.locators[0].chunkId = m.rows[1].chunkId = value;
    check(p, m, size === 256 ? p.answer_citation_locators.locators : []);
  }
});

test("accepts the 32-locator and 256-row limits and rejects either overflow", () => {
  const rows = Array.from({ length: 257 }, (_, i) => ({
    stem: "phiếu", displayChunkId: String(i), documentId: "fixture-doc",
    chunkId: "opaque:" + i, documentVersion: "rev1",
  }));
  for (const [count, rowCount] of [[32, 256], [33, 256], [32, 257]]) {
    const selected = rows.slice(0, count);
    const locators = selected.map(({ documentId, chunkId, documentVersion }) => ({ documentId, chunkId, documentVersion }));
    const p = { ...payload, answer_citations: selected.map(({ stem, displayChunkId }) => ({ stem, chunk_id: displayChunkId })),
      answer_citation_locators: { ...payload.answer_citation_locators, locators } };
    check(p, { ...manifest, rows: rows.slice(0, rowCount) }, count === 32 && rowCount === 256 ? locators : []);
  }
});

// Set R6_PD_PRODUCER_ROOT to a local #340 checkout at d68ca86600a34bc80a0555b13447f578e52265b9.
const producerRoot = process.env.R6_PD_PRODUCER_ROOT;
test("paired producer and consumer on the pinned physical-ID edge vectors", { skip: !producerRoot }, async t => {
  function pinned(path, blob) {
    const file = readFileSync(join(producerRoot, path));
    const digest = createHash("sha1").update(`blob ${file.length}\0`).update(file).digest("hex");
    assert.equal(digest, blob, path);
    return file;
  }
  const modulePath = "BE/shared/interfaces/citation_carrier.py";
  pinned(modulePath, "c40a26f57de2fea3b557e8300952112a19c25f8c");
  const fixtures = "BE/tests/fixtures/";
  const edges = JSON.parse(pinned(fixtures + "citation_locators_v2_edges.json", "77c7ff9fb9fe8e489867da48c16865fa8408b56a"));
  const base = JSON.parse(pinned(fixtures + edges.baseFixture, "3dcc2b1607e9fc90ac20220c30be4d19a0e7a6af"));
  const runProducer = `
import json, runpy, sys
carrier = runpy.run_path(sys.argv[1])
base, edges = json.load(sys.stdin)
output = []
for case in edges["cases"]:
    snapshot = []
    for row in base["manifest"]:
        chunk = case["chunkId"] if row["displayChunkId"] == edges["targetDisplayChunkId"] else row["chunkId"]
        doc, rev = row["documentId"], row["documentVersion"]
        locator = carrier["SourceLocator"](doc, chunk, rev, "fixture-unit")
        snapshot.append(carrier["DisplayGenerationBinding"](row["stem"], chunk, doc, rev, locator, row["displayChunkId"]))
    output.append(carrier["fixture_locator_extension"](base["checked"], tuple(snapshot), document_versions=base["documentVersions"]))
print(json.dumps(output))
`;
  const outputs = JSON.parse(execFileSync("python3", ["-IB", "-c", runProducer, join(producerRoot, modulePath)], {
    input: JSON.stringify([base, edges]), encoding: "utf8",
  }));
  const checked = base.checked;
  const citations = checked.answer_citations.map(({ stem, chunk_id }) => ({ stem, chunkId: chunk_id }));
  const target = citations.findIndex(c => c.chunkId === edges.targetDisplayChunkId);
  assert.ok(target >= 0);
  assert.equal(outputs.length, edges.cases.length);
  for (const [i, { chunkId, emit }] of edges.cases.entries()) {
    await t.test(`shared case ${i + 1}`, () => {
      const rows = base.manifest.map(row => row.displayChunkId === edges.targetDisplayChunkId ? { ...row, chunkId } : row);
      const candidate = structuredClone(base.extension);
      const locators = candidate.answer_citation_locators.locators;
      locators[target].chunkId = chunkId;
      assert.deepEqual(outputs[i], emit ? candidate : {});
      for (const extension of [outputs[i], candidate]) {
        const p = { ...checked, ...extension };
        check(p, { version: "study-checked-manifest-fixture-v2", rows }, emit ? locators : []);
        assert.deepEqual(Buffer.from(pickQueryDisplayText({ payload: p })), Buffer.from(checked.answer));
        assert.deepEqual(checkedAnswerCitations(p), citations);
      }
    });
  }
});


// Set R6_V2_ANSWER_PRODUCER_ROOT to an offline checkout of #340 96aebc8a68f4b07fa046328f5d8f44b60965a831.
const answerProducerRoot = process.env.R6_V2_ANSWER_PRODUCER_ROOT;
test("v2 producer and consumer share the pinned blank-answer rule", { skip: !answerProducerRoot }, async t => {
  function pinned(path, blob) {
    const file = readFileSync(join(answerProducerRoot, path));
    const digest = createHash("sha1").update(`blob ${file.length}\0`).update(file).digest("hex");
    assert.equal(digest, blob, path);
    return file;
  }
  const modulePath = "BE/shared/interfaces/citation_carrier.py";
  pinned(modulePath, "9cdec53a5bdcc2f41d3a42b5d1b1cbb84c8cbd08");
  const fixtures = "BE/tests/fixtures/";
  const vectors = JSON.parse(pinned(fixtures + "citation_locators_v2_answers.json", "687852257f3439a21d77273233715880d704c8f2"));
  const base = JSON.parse(pinned(fixtures + vectors.baseFixture, "3dcc2b1607e9fc90ac20220c30be4d19a0e7a6af"));
  const runProducer = `
import json, runpy, sys
carrier = runpy.run_path(sys.argv[1])
base, vectors = json.load(sys.stdin)
snapshot = []
for row in base["manifest"]:
    doc, chunk, rev = row["documentId"], row["chunkId"], row["documentVersion"]
    locator = carrier["SourceLocator"](doc, chunk, rev, "fixture-unit")
    snapshot.append(carrier["DisplayGenerationBinding"](row["stem"], chunk, doc, rev, locator, row["displayChunkId"]))
outputs = []
for case in vectors["cases"]:
    checked = dict(base["checked"], answer=case["answer"])
    before = json.dumps(checked, ensure_ascii=False)
    outputs.append(carrier["fixture_locator_extension"](checked, tuple(snapshot), document_versions=base["documentVersions"]))
    assert json.dumps(checked, ensure_ascii=False) == before
print(json.dumps(outputs))
`;
  const outputs = JSON.parse(execFileSync("python3", ["-IB", "-c", runProducer, join(answerProducerRoot, modulePath)], {
    input: JSON.stringify([base, vectors]), encoding: "utf8",
  }));
  const manifest = { version: "study-checked-manifest-fixture-v2", rows: base.manifest };
  assert.equal(outputs.length, vectors.cases.length);
  for (const [i, { name, answer, emit }] of vectors.cases.entries()) {
    await t.test(name, () => {
      const checked = { ...base.checked, answer };
      assert.deepEqual(outputs[i], emit ? base.extension : {});
      for (const extension of [outputs[i], base.extension]) {
        check({ ...checked, ...extension }, manifest, emit ? base.extension.answer_citation_locators.locators : []);
      }
    });
  }
});
