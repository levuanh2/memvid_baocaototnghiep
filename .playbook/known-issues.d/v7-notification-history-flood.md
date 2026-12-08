# V7: first notification poll turned the whole upload history into unread items

- Found 2026-12-08 by running V7 against a restored copy of the 2026-12-07 production dump
  (throwaway Postgres 17 container, `studymap_v7_test`; production untouched).
- Symptom: one existing user got 26 unread notifications on the first poll: 7 "Đã xử lý xong
  tài liệu" and 12 "Xử lý tài liệu thất bại" for documents uploaded weeks earlier, all stamped
  with the current time, plus 7 real "Đến hạn ôn".
- Root cause: `notifications.materialize()` inserted one row per completed/failed document and
  per finished summary/mindmap job with no time bound, and the row took `created_at = now()`.
  CI and fixtures never caught it: their users have no history.
- Fix: only document and job events from the last 7 days (`RECENT_EVENTS`) become
  notifications, and the row carries the event's own time. Documents use `created_at`, not
  `updated_at`, because opening a document bumps `updated_at`.
- Regression: `BE/tests/test_v7_api.py::test_v7_notifications_skip_old_history_and_keep_event_time`
  (fails on the old code).
