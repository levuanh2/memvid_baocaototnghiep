#!/bin/bash
# Usage (as root): unshare -n /home/user/w/lane/run.sh <run-name> real|control
set -u
RUN=$1; MODE=$2
W=/home/user/w; L=$W/lane; SRC=$W/src-fd8ee088/BE; PY=$W/venv/bin/python; P=/usr/lib/postgresql/16/bin
R=$W/runs/$RUN; rm -rf "$R"; mkdir -p "$R/pgdata" "$R/app/memory" "$R/pgsock"; chown -R pgtest "$R/pgdata" "$R/pgsock"
exec > "$R/run.log" 2>&1
python3 $L/lo_up.py
cat /proc/self/net/dev | awk 'NR>2{print "netdev:",$1}'
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY NO_PROXY no_proxy
runuser -u pgtest -- $P/initdb -D "$R/pgdata" -U postgres --auth=trust -E UTF8 --locale=C.UTF-8 >/dev/null
runuser -u pgtest -- $P/pg_ctl -D "$R/pgdata" -l "$R/pgsock/pg.log" -o "-c listen_addresses=127.0.0.1 -c port=5433 -c unix_socket_directories=$R/pgsock" -w start
$P/createdb -h 127.0.0.1 -p 5433 -U postgres m1ret_test
DB=postgresql://postgres@127.0.0.1:5433/m1ret_test
export SKIP_DOTENV=1 LANG=C.UTF-8 DATA_DIR=$R/app PROCESS_ROLE=web DATABASE_URL=$DB \
  AUTH_SECRET=m1-ret-throwaway-$(head -c8 /dev/urandom | od -An -tx1 | tr -d ' \n') \
  AUTH_PROTECT_APP_APIS=true HITL_ENABLED=off QUEUE_ENABLED=false APP_BUILD_SHA=fd8ee08820a95d96e0b4d893dbf92d6be34fc80d \
  JOBS_DB_PATH=$R/app/memory/jobs.sqlite LOG_DB_PATH=$R/app/memory/logs.sqlite \
  CONVERSATIONS_DB_PATH=$R/app/memory/conversations.sqlite USERS_DB_PATH=$R/app/memory/users.sqlite \
  OLLAMA_HOST=http://127.0.0.1:9 RERANK_BACKEND=identity NLI_ENABLED=0 \
  HF_HOME=$W/hf HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  LATE_CHUNKING=0 EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2
if [ "$MODE" = control ]; then export SKIP_MODEL_LOAD=1; else unset SKIP_MODEL_LOAD; fi
env | grep -E '^(AUTH_PROTECT|SKIP_MODEL|LATE_CH|EMBEDDING_MODEL|HF_HUB_OFFLINE|QUEUE_ENABLED|RERANK|NLI|PROCESS_ROLE|APP_BUILD)' | sort
cd $SRC
env -u DATABASE_URL TEST_DATABASE_URL=$DB $PY -m alembic upgrade head > $R/migrate.log 2>&1; echo "migrate_exit=$?"
$PY -m gunicorn -w 1 -k gthread --threads 4 -b 127.0.0.1:8080 --timeout 300 app.main:app > $R/web.log 2>&1 &
WEB=$!
for i in $(seq 1 240); do curl -fsS -o /dev/null http://127.0.0.1:8080/health && break; sleep 1; done
echo "health_after_s=$i"
$PY -I $L/client.py $L/cfg.json $R/client.json $R/priv.json; echo "client_exit=$?"
$PY $L/verify.py $R/client.json $L/cfg.json $R/verify.json > $R/verify.out 2> $R/verify.err; echo "verify_exit=$?"
[ -f $R/priv.json ] && { $PY -I $L/client_delete.py $R/priv.json $R/delete.json; echo "delete_exit=$?"; }
rm -f $R/priv.json
kill $WEB; wait $WEB 2>/dev/null
runuser -u pgtest -- $P/pg_ctl -D "$R/pgdata" -m fast stop
echo done
