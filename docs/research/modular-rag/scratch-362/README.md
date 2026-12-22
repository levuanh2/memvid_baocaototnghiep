# #362 isolated evidence handoff (not a PR)

App reference `8fb3043fe0344661b7a251c86e7644dc7ac5431a`. Synthetic data only. No changes to app, migrations, main, integration, Draft #362 or workflows.

- `layout/`: contributor-only synthetic layout comparison with raw samples, digests, ordering, environment and helpers. To replay, copy layout to a scratch directory beside an exact checkout named `rev362`; then follow its METHOD with your isolated Python environment (the original venv name is illustrative). Avoid touching real data or using provider credentials.
- `pg/`: disposable local PostgreSQL acceptance harness. The checked-in receipt is **NOT RUN**; offline Python self-checks are not DB tests. Follow README; PostgreSQL 17 server + client, Psycopg 3, isolated non-root execution, no hosted DSN. Neither tool is enabled by CI on this branch. Do not merge.
