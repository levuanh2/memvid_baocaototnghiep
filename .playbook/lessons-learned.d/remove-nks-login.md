## Removing an auth provider without dropping DB history (2026-12-10)

When retiring an external auth provider (`nks`) whose users were provisioned into `users` with a random unguessable `password_hash` and linked in `identities`:

1. **Keep the schema, drop only the reads/writes.** Leaving `identities` and `users.avatar_url` intact avoids risky schema migrations while cleanly severing runtime coupling (`application/auth.py` only accepts `"local"`, and `/auth/me` + `/auth/refresh` always return `"provider": "local"` without reading `identities`).
2. **Unblock recovery before cutting login.** Password-reset tooling (`application/dat_lai_mat_khau.py` and `scripts/tao_link_dat_lai_mat_khau.py`) previously refused any user linked to `"nks"`. Removing that guard is required so legacy NKS-only accounts can set a local password via a one-time reset link rather than being permanently locked out.
3. **Regenerate route snapshots, never hand-edit.** Removing the 6 `/auth/nks/*` and `/me/nks/*` Flask routes must update `BE/tests/snapshots/url_map.json` via `python -m tests.test_url_map_snapshot --ghi-lai` alongside updating the expected rule count (`126` → `120`) in `test_url_map_snapshot.py`.
