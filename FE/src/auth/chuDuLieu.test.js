// @vitest-environment jsdom
// Codex review of PR 281, round 5 (2026-12-10): data kept in localStorage (sources being processed,
// palette search history) belongs to one account. A different verified account drops it before
// anything reads it; the same account keeps it.
import { afterEach, expect, it } from "vitest";
import { nhanChuDuLieu } from "./phienNguoiDung";
import { nhoNguon, nguonConDangXuLy } from "../utils/nguonDangXuLy";

const LICH_SU = "memvidx.palette.history.v1";
afterEach(() => localStorage.clear());

function aCoDuLieu() {
  nhanChuDuLieu("a");
  nhoNguon({ sourceId: "src-a", filename: "tai-lieu-cua-a.pdf" });
  localStorage.setItem(LICH_SU, JSON.stringify({ timKiem: ["bí mật của A"], lenh: [] }));
  expect(nguonConDangXuLy().length).toBe(1);
}

it("another account drops the previous account's stored data", () => {
  aCoDuLieu();
  nhanChuDuLieu("b");
  expect(nguonConDangXuLy()).toEqual([]);
  expect(localStorage.getItem(LICH_SU)).toBeNull();
});

it("data with no recorded owner (written before the owner key) is dropped, not given to B (round 6)", () => {
  nhoNguon({ sourceId: "src-a", filename: "tai-lieu-cua-a.pdf" });
  localStorage.setItem(LICH_SU, JSON.stringify({ timKiem: ["bí mật của A"], lenh: [] }));
  nhanChuDuLieu("b");
  expect(nguonConDangXuLy()).toEqual([]);
  expect(localStorage.getItem(LICH_SU)).toBeNull();
});

it("the same account keeps it", () => {
  aCoDuLieu();
  nhanChuDuLieu("a");
  expect(nguonConDangXuLy().length).toBe(1);
  expect(localStorage.getItem(LICH_SU)).not.toBeNull();
});
