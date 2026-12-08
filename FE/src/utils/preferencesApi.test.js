import { describe, expect, it, vi, beforeEach } from "vitest";
import { SETTINGS_TABS, resolveSettingsTab } from "../components/Layout/settingsTabs";

const mockApiFetch = vi.fn();
vi.mock("./api", () => ({
  apiFetch: (...args) => mockApiFetch(...args),
  _appError: async (res) => {
    const body = await res.json().catch(() => ({}));
    const err = new Error(body?.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.body = body;
    return err;
  },
}));

import { getPreferences, normalisePreferences, updatePreferences } from "./preferencesApi";

describe("preferencesApi & settingsTabs", () => {
  beforeEach(() => {
    mockApiFetch.mockReset();
  });

  it("defines all 5 tabs and resolves unknown tab to ho-so", () => {
    expect(SETTINGS_TABS.map((t) => t.key)).toEqual([
      "ho-so", "giao-dien", "thong-bao", "muc-dung-ai", "du-lieu-bao-mat",
    ]);
    expect(resolveSettingsTab("thong-bao")).toBe("thong-bao");
    expect(resolveSettingsTab("unknown")).toBe("ho-so");
    expect(resolveSettingsTab(null)).toBe("ho-so");
  });

  it("normalises partial or empty preference payloads safely", () => {
    expect(normalisePreferences({})).toEqual({
      major: null,
      goal: null,
      notify: { review_due: true, ingest: true, jobs: true },
    });
    expect(normalisePreferences({ major: "CNTT", goal: "", notify: { ingest: false } })).toEqual({
      major: "CNTT",
      goal: null,
      notify: { review_due: true, ingest: false, jobs: true },
    });
  });

  it("GET and PUT /api/me/preferences work and propagate 400 reason", async () => {
    mockApiFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ major: "Toán", goal: null, notify: { review_due: true, ingest: true, jobs: false } }),
    });
    const loaded = await getPreferences();
    expect(mockApiFetch).toHaveBeenCalledWith("/api/me/preferences");
    expect(loaded.major).toBe("Toán");
    expect(loaded.notify.jobs).toBe(false);

    mockApiFetch.mockResolvedValueOnce({
      ok: false,
      status: 400,
      json: async () => ({ error: "Mục tiêu tối đa 120 ký tự" }),
    });
    await expect(updatePreferences({ goal: "x".repeat(121) })).rejects.toMatchObject({
      status: 400,
      message: "Mục tiêu tối đa 120 ký tự",
    });
  });
});
