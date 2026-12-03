// XB-6 (V9.3 final QA): equivalent hex colours must be one value once they cross a save or
// comparison boundary. The colour field already stores "#RRGGBB" in upper case, but WebKit/Safari
// report `<input type="color">` in upper case while Chromium/Firefox report lower case, and saved
// payloads (localStorage, PATCH body, older records) can carry either. The sanitizer is the one
// boundary every saved appearance goes through.
import { describe, it, expect } from "vitest";
import { normalizeHexColor, sanitizeAppearancePayload } from "./mindMapAppearanceV2";

const payload = (hex) => ({
  version: 2,
  preset: "study",
  overrides: {
    canvas: { background: hex },
    node: { root: { fill: hex, textColor: hex, borderColor: hex }, branch: {}, leaf: {} },
    connector: { colorMode: "fixed", fixedColor: hex },
  },
});

describe("XB-6: one canonical form for equivalent hex colours", () => {
  it("normalizeHexColor upper-cases a valid #rrggbb and rejects anything else", () => {
    expect(normalizeHexColor("#a1b2c3")).toBe("#A1B2C3");
    expect(normalizeHexColor("#A1b2C3")).toBe("#A1B2C3");
    expect(normalizeHexColor("#A1B2C3")).toBe("#A1B2C3");
    for (const bad of ["a1b2c3", "#abc", "#a1b2c3ff", "", null, undefined, 42]) expect(normalizeHexColor(bad)).toBeNull();
  });

  it("a lower-case and an upper-case payload sanitize to the same saved appearance", () => {
    const lower = sanitizeAppearancePayload(payload("#a1b2c3"));
    const upper = sanitizeAppearancePayload(payload("#A1B2C3"));
    expect(lower).toEqual(upper);
    expect(lower.overrides.node.root.fill).toBe("#A1B2C3");
    expect(lower.overrides.canvas.background).toBe("#A1B2C3");
    expect(lower.overrides.connector.fixedColor).toBe("#A1B2C3");
  });

  it("named canvas backgrounds are kept as they are", () => {
    expect(sanitizeAppearancePayload(payload("light")).overrides.canvas.background).toBe("light");
  });
});
