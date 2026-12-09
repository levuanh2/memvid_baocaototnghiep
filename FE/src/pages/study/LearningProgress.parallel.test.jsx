// @vitest-environment jsdom
// Perf (Phase I, 2026-12-09): the progress page starts every request at once. The stat-row
// extras (weekly activity, review queue) used to wait for the four main requests to finish.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import {
  getLibrary, getProgressAttempts, getProgressConcepts, getProgressOverview,
} from "../../utils/studyApi";
import { getReviewQueue, getWeeklyActivity } from "../../utils/v7Api";
import LearningProgress from "./LearningProgress";

vi.mock("../../utils/v7Api", async (original) => ({
  ...(await original()), getReviewQueue: vi.fn(), getWeeklyActivity: vi.fn(),
}));
vi.mock("../../utils/studyApi", async (original) => ({
  ...(await original()),
  getLibrary: vi.fn(), getProgressOverview: vi.fn(), getProgressConcepts: vi.fn(), getProgressAttempts: vi.fn(),
}));
vi.mock("../../components/study/StudyShell", () => ({ default: ({ children }) => children }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
afterEach(() => { act(() => root?.unmount()); vi.clearAllMocks(); });

it("asks for the stat-row extras without waiting for the main requests", async () => {
  const never = () => new Promise(() => {});
  for (const fn of [getProgressOverview, getProgressConcepts, getProgressAttempts, getLibrary]) fn.mockImplementation(never);
  getWeeklyActivity.mockImplementation(never);
  getReviewQueue.mockImplementation(never);
  root = createRoot(document.createElement("div"));
  await act(async () => { root.render(<MemoryRouter><LearningProgress /></MemoryRouter>); });
  expect(getProgressOverview).toHaveBeenCalledTimes(1);
  expect(getWeeklyActivity).toHaveBeenCalledTimes(1);
  expect(getReviewQueue).toHaveBeenCalledTimes(1);
});
