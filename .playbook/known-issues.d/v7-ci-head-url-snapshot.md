# V7 CI head and URL snapshot drift

- PostgreSQL migration tests still asserted the old Alembic head `20261119_review_item_guard` after adding `20261207_v7_notify`. Successful upgrades therefore failed their version assertions, and a refused guard/archive downgrade also compared against the wrong starting head.
- The V7 API added nine Flask URL rules without regenerating the checked-in URL map snapshot or updating its explicit route count from 114 to 123.
