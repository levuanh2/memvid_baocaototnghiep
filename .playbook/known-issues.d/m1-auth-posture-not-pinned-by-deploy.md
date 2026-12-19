# M1: authenticated-only posture is not pinned by the deploy (OPEN, 2026-12-14)

- **Status:** open finding RG-01, not fixed. Found by reading code; nothing was read from production.
- **Symptom (expected):** if the host `.env` loses or misspells `AUTH_PROTECT_APP_APIS`, every app route runs in open mode (the flag's documented behaviour) and the deploy still passes: `/health` and `/ready` stay green and report nothing about the posture.
- **Root cause:** the code default is `false` (`BE/app/main.py` `_auth_protect_enabled`), `.env.example` says `false`, `docker-compose.prod.yml` does not set it and `scripts/_lib.sh` `validate_env` does not require it.
- **Evidence:** `BE/tests/test_m1_auth_only_acceptance.py::test_production_compose_pins_authenticated_only_posture` (strict xfail). The route sweep in the same file proves the gate holds when the flag is on.
- **Not changed here:** compose, deploy scripts and `/ready` (production pipeline is out of this track's scope). Proposals in `docs/release/m1/RELEASE-GATE-REVIEW.md`.
- **Prevention:** a release posture that a security claim depends on is pinned in the deploy configuration or checked by readiness, never left to a host file alone.
