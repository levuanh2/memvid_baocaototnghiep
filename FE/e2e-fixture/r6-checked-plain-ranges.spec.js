import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";


const root = "https://fixture.invalid/";
const directory = new URL("../../docs/research/modular-rag/round6/typed-blocks-fixture/", import.meta.url);
const resources = new Map([
  [root, { contentType: "text/html", body: "<!doctype html><meta charset=utf-8><title>Range fixture</title>" }],
]);
for (const name of ["range-adoption.mjs", "structured-ranges.mjs"]) {
  resources.set(root + name, {
    contentType: "text/javascript",
    body: readFileSync(new URL(name, directory)),
  });
}

const answer = "Tie\u0302\u0301ng Việt";
const status = "Đang kiểm tra: ";
const whole = { kind: "heading", level: 2, start: 2, end: 5, text: "e\u0302\u0301" };

test.use({ offline: true, serviceWorkers: "block" });

for (const [name, start, disableSegmenter, expected] of [
  ["whole grapheme", 2, false, [whole]],
  ["split grapheme", 3, false, []],
  ["missing segmenter", 2, true, []],
]) {
  test(name, async ({ context, page }) => {
    const unexpected = [];
    await context.route("**/*", async route => {
      const request = route.request();
      const resource = resources.get(request.url());
      if (request.method() === "GET" && resource) {
        await route.fulfill(resource);
      } else {
        unexpected.push(request.url());
        await route.abort();
      }
    });
    if (disableSegmenter) {
      await page.addInitScript(() => Object.defineProperty(Intl, "Segmenter", { value: undefined }));
    }
    await page.goto(root);
    const result = await page.evaluate(async ({ answer, status, start }) => {
      const { prepareCheckedAnswerRanges } = await import("/range-adoption.mjs");
      const projection = prepareCheckedAnswerRanges({
        evidence_status: "VERIFIED_PROVENANCE",
        answer_render_mode: "checked_plaintext_v2",
        answer,
        answer_structured_ranges: {
          version: "study-structured-ranges-fixture-v1",
          ranges: [{ kind: "heading", level: 2, start, text: answer.slice(start, 5) }],
        },
      }, status);
      return { projection, bytes: Array.from(new TextEncoder().encode(projection.answer)) };
    }, { answer, status, start });
    expect(result.projection).toEqual({ answer, status, semanticSupport: "unknown", ranges: expected });
    expect(result.bytes).toEqual(Array.from(Buffer.from(answer, "utf8")));
    expect(unexpected).toEqual([]);
  });
}
