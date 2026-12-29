import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";


const directory = new URL("../../docs/research/modular-rag/round6/typed-blocks-fixture/", import.meta.url);
const structured = readFileSync(new URL("structured-ranges.mjs", directory)).toString("base64");
const adoption = readFileSync(new URL("range-adoption.mjs", directory), "utf8");
const documentHtml = `<!doctype html><meta charset=utf-8><title>Range fixture</title>
<base href="http://127.0.0.1/">
<script type="importmap">{"imports":{"./structured-ranges.mjs":"data:text/javascript;base64,${structured}"}}</script>
<script type="module">${adoption}
globalThis.prepareFixtureRanges = prepareCheckedAnswerRanges;
</script>`;
const entry = "data:text/html;base64," + Buffer.from(documentHtml).toString("base64");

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
      unexpected.push(route.request().url());
      await route.abort();
    });
    if (disableSegmenter) {
      await page.addInitScript(() => Object.defineProperty(Intl, "Segmenter", { value: undefined }));
    }
    await page.goto(entry);
    const result = await page.evaluate(async ({ answer, status, start }) => {
      const projection = globalThis.prepareFixtureRanges({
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
