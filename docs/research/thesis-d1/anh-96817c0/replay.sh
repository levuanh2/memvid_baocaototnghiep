#!/usr/bin/env bash
# Start in a disposable parent containing candidate/, pin/ and infra/env.
set -eu
test "$(git -C pin rev-parse HEAD)" = 96817c0f0498d1498642b08c95440bf780068878
test -z "$(git -C pin status --porcelain)"
test ! -e pin/BE/.env
test ! -e infra/db
export PATH="$PWD/infra/env/bin:$PATH"
export SKIP_MODEL_LOAD=1 HF_HUB_OFFLINE=1 MEMVID_DISABLE_LC_DEFAULTS=1 TESTING=1
export TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55493/studymap_test
export REDIS_URL=""
export LD_LIBRARY_PATH="$PWD/infra/node_modules/@embedded-postgres/linux-x64/native/lib"
export PATH="$LD_LIBRARY_PATH/../bin:$PATH"
for f in "$LD_LIBRARY_PATH"/*60.2; do ln -sf "$f" "${f%.2}"; done
initdb -D infra/db -U postgres -A trust -E UTF8
pg_ctl -D infra/db -l "$PWD/infra/db.log" -o "-k '' -p 55493 -h 127.0.0.1" start
trap 'if [[ -n "${red:-}" ]]; then kill -TERM "$red" || true; fi; pg_ctl -D infra/db stop' EXIT
python -c 'import psycopg; psycopg.connect("postgresql://postgres@127.0.0.1:55493/postgres",autocommit=True).execute("create database studymap_test")'
redis-server --bind 127.0.0.1 --port 56389 --save "" >infra/redis.log 2>&1 &
red=$!
sleep 1
kill -0 "$red"
(
 cd pin/BE
 export PYTHONPATH=$PWD
 python -m scripts.setup_test_db
 bash ../../candidate/components.sh
 REDIS_URL=redis://127.0.0.1:56389/5 python -m pytest -p tests.conftest ../../candidate/test_cases.py -q --tb=no -k "not d04"
)
(cd pin/FE && VITE_API_BASE=http://localhost node_modules/.bin/vite build --outDir ../../infra/delta-dist)
fail=0
(cd pin/BE && PYTHONPATH=$PWD python -m pytest -p tests.conftest ../../candidate/test_cases.py -q --tb=no -k d04) || fail=1
# views checks ReaderPane independently. ui checks D05 then the two D19 clicks.
for script in views ui routes; do node "candidate/$script.mjs" || fail=1; done
exit "$fail"
