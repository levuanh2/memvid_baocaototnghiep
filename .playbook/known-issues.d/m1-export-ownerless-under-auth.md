# M1: ownerless mind-map exports open to any signed-in user under auth (OPEN, 2026-12-14)

- **Status:** open finding M1-PD-001 (RG-10), raised by Personal Dot on PR #330. Not fixed on the candidate. Reproduced in isolation only; nothing was read from production.
- **Symptom (expected):** with `AUTH_PROTECT_APP_APIS` on, an export row whose `user_id` is empty (written while auth was off) answers 200 to any signed-in user on `GET /mindmaps/exports/<id>`, `POST .../cancel`, `GET .../download` and `GET .../download?token=...`, and the status call mints a download token for that user.
- **Root cause:** `_export_job_owner_or_404` and `download_mindmap_export` in `BE/app/main.py` skip the owner check when the job has no owner (`not job_owner`), so "signed in" is taken as "owner".
- **Evidence:** `BE/tests/test_m1_export_ownership.py` (4 strict xfails for the ownerless channels, 3 passing checks for owner and foreign-owner isolation).
- **Proposed fix:** `docs/release/m1/patches/M1-PD-001-export-ownership.patch`. Under enforcement, an absent owner is denied and only the owner is served; auth-off behaviour is unchanged. Checked in a scratch worktree; not applied here because the candidate change belongs to Dot Business.
- **Prevention:** under enforcement, an ownership check fails closed when the owner field is empty. "No owner recorded" never means "anyone signed in".
