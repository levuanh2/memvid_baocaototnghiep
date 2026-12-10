import { expect, it } from "vitest";
import { boTieuDeTrung } from "./readerHeading";

it("drops a first line that repeats the section heading", () => {
  expect(boTieuDeTrung("## Phân loại\n\nTội phạm được chia…", "Phân loại")).toBe("Tội phạm được chia…");
  expect(boTieuDeTrung("**PHÂN LOẠI:**\nNội dung", "Phân loại")).toBe("Nội dung");
  expect(boTieuDeTrung("  Phân  loại.\nNội dung", "Phân loại")).toBe("Nội dung");
});

it("keeps a first line that only looks similar", () => {
  const text = "Phân loại tội phạm theo mức độ\nNội dung";
  expect(boTieuDeTrung(text, "Phân loại")).toBe(text);
  expect(boTieuDeTrung("1. Phân loại\nNội dung", "Phân loại")).toBe("1. Phân loại\nNội dung");
});

it("keeps the text when there is no title", () => {
  expect(boTieuDeTrung("Phân loại\nx", "")).toBe("Phân loại\nx");
  expect(boTieuDeTrung("Phân loại\nx", null)).toBe("Phân loại\nx");
});

it("a chunk that is only the heading becomes empty", () => {
  expect(boTieuDeTrung("# Phân loại", "Phân loại")).toBe("");
});

it("keeps underscores and asterisks inside the line (Codex review #281)", () => {
  expect(boTieuDeTrung("AB\nNội dung", "A_B")).toBe("AB\nNội dung");
  expect(boTieuDeTrung("A_B\nNội dung", "AB")).toBe("A_B\nNội dung");
  expect(boTieuDeTrung("_A_B_\nNội dung", "A_B")).toBe("Nội dung");
});
