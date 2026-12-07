# V9.3 scope acceptance and accepted differences

Recorded 2026-12-03 from the owner's "Release hardening & final GO/NO-GO" brief (Task 1).
V9.3 feature scope is frozen; no new redesign starts in V9.3.

## Deferred to V9.4 (owner-accepted)

| Id | Feature | V9.3 state | V9.4 priority |
|---|---|---|---|
| N1 | Notifications | Not implemented. No route, no API, no placeholder UI that pretends to work. | Normal |
| N2 | Notification preferences | Not implemented (depends on N1). | Normal |
| N3 | Password recovery ("Quên mật khẩu") | Not implemented. No `#/forgot` route, no link on the login page. | **High** (account recovery) |
| N4 | SRS / flashcard review | Not implemented. Bottom nav has no "Review" item. | Normal |
| N5 | Privacy export / deletion in the app | Not implemented in the UI or API. | **High** (privacy) |

Rule kept for V9.3: no fake API, mock endpoint or backend capability is added to make these
look present. Until N3 and N5 ship, the manual procedure in
[PRIVACY_REQUEST_PROCEDURE.md](PRIVACY_REQUEST_PROCEDURE.md) handles account-recovery and
privacy requests, and it must be operational before release.

## Accepted differences from the V9.3 spec

| Spec item | Spec says | V9.3 ships | Why accepted | Evidence |
|---|---|---|---|---|
| 10-01 Notes | Notes per document | **Browser-only preview**: one note per user and document in `localStorage`; no server sync; a blocked-storage message is shown | Spec allows a local preview; server notes need a backend contract (V9.4) | `NotesPane.test.jsx`, `notes-preview.spec.js` |
| 11-02 Quiz flow | Per-question "Kiểm tra đáp án" with an explanation after each question | **Whole-quiz submission**: answer all, confirm "Nộp bài?", explanations on the result page | Product decision; grading runs as one job per attempt | `QuizTaking*.test.jsx` |
| 13-01 Profile | Name, field, goal; "Tên hiển thị" | No "Tên hiển thị" field: the **NKS profile rules** keep the account name independent of the study profile | Identity is owned by NKS; the app does not overwrite it | `ProfileEditForm.jsx`, `ProfileSections.test.jsx` |
| 06-02 Mode select | Select at <= 700 px | Select below 1600 px (owner decision, #212) | Header fit across laptop widths | `laptop-header.spec.js`, `mode-hint.spec.js` |
| 02-03 / P3 header | 44 px controls | **Previously approved layout** (#237): 44 px on mobile and the account control; laptop header controls per the approved layout | Owner chose the layout in the F7 review | `laptop-header.spec.js`, `remediation/v93-f7-verification.md` |
| 01-09 / 13-02 Settings | Appearance, notifications, privacy sections | Profile + usage only; theme toggle in the header; no motion toggle | Notifications and privacy depend on N1/N5 | `ProfileSections.test.jsx` |

These rows are deviations, not defects. Anything not in this table that differs from the spec
is still an open issue (`final-qa/v93-open-issues.md`).

## Not accepted by this document

- Cross-browser failures: tracked one by one by exact test id (`FE/e2e-fixture/xb-known-failures.json`
  and the open-issues list). A failure is not accepted because it predates the release.
- Real-device and assistive-technology checks: still open gates (see
  [DEVICE_AND_WORD_GATES.md](DEVICE_AND_WORD_GATES.md)).
