// V93-F7 (P11): keyboard and screen-reader focus through a quiz (real app, API mocked, fake data):
// moving to another question puts focus on that question; after hand-in, focus is on the result's
// title. At 390 and 1440 px.
import { test, expect } from "@playwright/test";

const json = (body) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
const QUESTIONS = [1, 2, 3].map((n) => ({
  question_id: `q${n}`, question_text: `Câu hỏi số ${n} về tiến trình?`, question_type: "multiple_choice",
  options: ["A", "B", "C", "D"], concept_tags: ["Tiến trình"],
}));
const RESULT = {
  attempt_id: "att-1", quiz_id: "quiz-1", status: "graded", score: 2, max_score: 3, percentage: 66.7,
  correct_count: 2, incorrect_count: 1, total_questions: 3, duration_seconds: 30, questions: [],
};

async function openQuiz(page, width) {
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => {
    localStorage.setItem("memvid-token", "fixture-token");
    localStorage.setItem("studymap.hint.modes.v1", "1");
  });
  await page.route(/localhost:8080\//, (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (p === "/auth/me") return route.fulfill(json({ user: { id: "u1", email: "u1@example.test", provider: "local" } }));
    if (p === "/api/quizzes/quiz-1/attempts") return route.fulfill(json({ quiz: { title: "Hệ điều hành", questions: QUESTIONS }, attempt_id: "att-1", answers: [], status: "in_progress" }));
    if (p === "/api/attempts/att-1/answers") return route.fulfill(json({}));
    if (p === "/api/attempts/att-1/submit") return route.fulfill(json({ status: "graded" }));
    if (p === "/api/quizzes/results/att-1") return route.fulfill(json(RESULT));
    return route.fulfill(json({}));
  });
  await page.goto("/app/study/quiz/quiz-1");
  await expect(page.getByRole("heading", { name: "Câu hỏi số 1 về tiến trình?" })).toBeVisible();
}

for (const width of [390, 1440]) {
  test(`${width}px: the next and previous question take focus on the question itself`, async ({ page }) => {
    await openQuiz(page, width);
    // Opening the quiz does not move focus onto question 1 (only a change of question does).
    await expect(page.getByRole("heading", { name: "Câu hỏi số 1 về tiến trình?" })).not.toBeFocused();
    await page.getByRole("button", { name: /Câu sau/ }).click();
    await expect(page.getByRole("heading", { name: "Câu hỏi số 2 về tiến trình?" })).toBeFocused();
    await page.getByRole("button", { name: /Câu trước/ }).click();
    await expect(page.getByRole("heading", { name: "Câu hỏi số 1 về tiến trình?" })).toBeFocused();
  });

  test(`${width}px: after hand-in, focus is on the result title`, async ({ page }) => {
    await openQuiz(page, width);
    for (let n = 1; n <= 3; n += 1) {
      await page.getByRole("radiogroup", { name: `Đáp án câu ${n}` }).locator("label").first().click();
      if (n < 3) await page.getByRole("button", { name: /Câu sau/ }).click();
    }
    await page.getByRole("button", { name: "Nộp bài" }).click();
    const confirm = page.getByRole("button", { name: /Nộp bài|Xác nhận/ }).last();
    if (await confirm.isVisible()) await confirm.click();
    await expect(page).toHaveURL(/\/app\/study\/result\/att-1$/);
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  });
}
