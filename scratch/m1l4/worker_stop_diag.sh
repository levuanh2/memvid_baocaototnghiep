#!/usr/bin/env bash
# Scratch diagnostic: how the Guided worker answers docker stop (fake data, throwaway DB).
set -u
IMG="$1"; PG="$2"; DB=m1diag_test
docker run -d --name diag_db --network host -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=$DB --tmpfs /var/lib/postgresql/data "$PG" >/dev/null
for i in $(seq 60); do docker exec diag_db pg_isready -h 127.0.0.1 -U postgres -d $DB >/dev/null 2>&1 && break; sleep 1; done; sleep 2
docker run --rm --network host -e SKIP_DOTENV=1 -e TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/$DB --entrypoint python "$IMG" -m alembic upgrade head >/dev/null 2>&1; echo "migrate exit=$?"
run_worker() { # name extra-args...
  local n="$1"; shift
  docker run -d --name "$n" --network host "$@" -e SKIP_DOTENV=1 -e DATABASE_URL=postgresql://postgres@127.0.0.1:5432/$DB \
    -e PROCESS_ROLE=mindmap-worker -e GUIDED_JOB_STORE_BACKEND=postgres -e GUIDED_WORKER_POLL_SECONDS=1 -e DATA_DIR=/app \
    -e LOG_DB_PATH=/tmp/logs.sqlite -e PYTHONFAULTHANDLER=1 "$IMG" python -m app.jobs.guided_worker >/dev/null
}
for variant in plain init; do
  n="w_$variant"; extra=(); [ "$variant" = init ] && extra=(--init)
  run_worker "$n" "${extra[@]}"
  sleep 25
  echo "== $variant: state before stop: $(docker inspect --format '{{.State.Status}} restarts={{.RestartCount}} pid1={{.Path}} {{.Args}}' $n)"
  docker exec "$n" sh -c 'cat /proc/1/status | grep -E "SigCgt|SigIgn|SigBlk"; ps -o pid,stat,cmd -p 1 2>/dev/null || true' 2>&1
  docker exec diag_db psql -U postgres -d $DB -tAc "SELECT worker_id, heartbeat_at FROM guided_mindmap_worker_heartbeats ORDER BY heartbeat_at DESC LIMIT 2"
  t0=$(date +%s.%N); docker stop -t 20 "$n" >/dev/null; t1=$(date +%s.%N)
  echo "== $variant: stop took $(python3 -c "print(round($t1-$t0,1))") s, exit=$(docker inspect --format '{{.State.ExitCode}}' $n)"
  echo "-- logs"; docker logs --tail 40 "$n" 2>&1
  docker rm -f "$n" >/dev/null
done
docker rm -f diag_db >/dev/null
