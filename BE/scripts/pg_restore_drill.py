"""Logical Postgres backup and restore drill (GATE-1 section 5), fail-closed.

    # dump only (any source label; the only mode allowed for production)
    python -m scripts.pg_restore_drill --source-label production --source-env PROD_OWNER_URL \
        --out /secure/backups
    # full drill: dump, restore into an EMPTY loopback *_test database, compare
    python -m scripts.pg_restore_drill --source-label local-test --source-env SRC_URL \
        --target-env RESTORE_URL --out /secure/backups

Source labels:
  local-test   loopback *_test database (the migration test-target rules).
  hosted-test  Supabase TEST project: session pooler as the owner, `--expect-ref` and a
               distinct `--deny-ref` (production), the production ref may not appear.
  production   must match ALEMBIC_PRODUCTION_HOST / ALEMBIC_PRODUCTION_DB, as for
               migrations. Dump only: production rows are never restored anywhere by this
               tool; the dump is checked with `pg_restore --list` against the source tables.

What it does: one REPEATABLE READ READ ONLY transaction exports a snapshot; row counts of
every `public` table and the Alembic revision are read in it, and `pg_dump --snapshot`
dumps exactly that state (`--format=custom --schema=public`). Restore (drill only) runs
`pg_restore --no-owner --no-acl --exit-on-error --single-transaction` into a target that
must be loopback, end in `_test`, differ from the source and from DATABASE_URL, and hold no
`public` table. Then the restored revision and every table's row count must equal the
snapshot. Grants are not restored (`--no-acl`): run `scripts.db_roles apply` on the target
before pointing the app at it. RLS policies ARE restored and name `studymap_app` /
`studymap_readonly`: those cluster roles must already exist on the target server
(`docs/RUNBOOK_DB_ROLES.md`), or the restore fails as a whole and leaves the target empty.

Never reads DATABASE_URL as a source; URLs come only from the env vars named on the
command line; passwords go to the child processes as PGPASSWORD, never in argv or output.
The output directory must be outside the repository (a dump holds personal data). Writes
`<out>/<dump>.json` with timings (dump, restore, verify), sizes and the dump's sha256.
Exit 0 pass, 1 mismatch or tool failure, 2 refused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.e2e_guard import LOOPBACK, REF, pooler_url_problems  # noqa: E402
from shared.migration_guard import (  # noqa: E402
    ALLOWED_TEST_QUERY_KEYS, CHE_DO_PRODUCTION, CHE_DO_TEST, LIBPQ_TARGET_VARS,
    MigrationTargetRejected, danh_tinh, kiem_tra_dich, libpq_target_vars_set, sanitize)

REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS = ("local-test", "hosted-test", "production")
#: A cluster with these roles is a Supabase-managed server, whatever host name reached it
#: (for example a loopback tunnel): never a restore target (Codex #250).
HOSTED_MARKER_ROLES = ("supabase_admin", "supabase_auth_admin", "supabase_storage_admin")


class DrillRefused(RuntimeError):
    pass


def _guard(url: str, mode: str, env, live_db_name=None) -> None:
    try:
        kiem_tra_dich(url, mode, live_db_name=live_db_name, env=env)
    except MigrationTargetRejected as e:
        raise DrillRefused(str(e)) from None


def _query_ok(url: str, what: str) -> None:
    """Only sslmode / connect_timeout / application_name: any other query key could move the
    target or carry a secret into pg_dump/pg_restore argv (Codex #250 P1)."""
    keys = sorted({k.lower() for k, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)}
                  - ALLOWED_TEST_QUERY_KEYS)
    if keys or urlsplit(url).fragment:
        raise DrillRefused(f"{what} URL has query keys {keys or ['#fragment']}; "
                           f"only {sorted(ALLOWED_TEST_QUERY_KEYS)} are allowed")


def _same_db(a: str, b: str) -> bool:
    """Host+database identity with every loopback alias treated as one host."""
    (ha, da), (hb, db) = danh_tinh(a), danh_tinh(b)
    ha = "loopback" if ha in LOOPBACK else ha
    hb = "loopback" if hb in LOOPBACK else hb
    return (ha, da) == (hb, db)


def check_target(url: str, source_url: str, env) -> None:
    _query_ok(url, "target")
    host, _ = danh_tinh(url)
    if host not in LOOPBACK:
        raise DrillRefused(f"restore target must be loopback, got {sanitize(url)}")
    _guard(url, CHE_DO_TEST, env)
    if _same_db(url, source_url):
        raise DrillRefused("restore target is the source database")
    prod = env.get("DATABASE_URL") or ""
    if prod and _same_db(url, prod):
        raise DrillRefused("restore target is DATABASE_URL")


def source_ref(url: str) -> str:
    """Supabase project ref a URL points at ("" if none): host db.<ref>.supabase.co, or the
    pooler user postgres.<ref> on *.pooler.supabase.com. Recorded in the report so the deploy
    backup gate can bind a dump to its project; `source` (host:port/db) cannot, because every
    project in a region shares the pooler host (Codex V9.5 #255 round 2)."""
    u = urlsplit(url or "")
    host = (u.hostname or "").lower()
    if (m := re.fullmatch(r"db\.([a-z]{20})\.supabase\.co", host)):
        return m.group(1)
    user = unquote(u.username or "")
    if host.endswith(".pooler.supabase.com") and (m := re.fullmatch(r"postgres\.([a-z]{20})", user)):
        return m.group(1)
    return ""


def check_source(label: str, url: str, env, *, expect_ref: str, deny_ref: str) -> None:
    _query_ok(url, "source")
    if label == "local-test":
        if danh_tinh(url)[0] not in LOOPBACK:
            raise DrillRefused(f"local-test source must be loopback, got {sanitize(url)}")
        _guard(url, CHE_DO_TEST, env)
    elif label == "hosted-test":
        if not (REF.fullmatch(expect_ref) and REF.fullmatch(deny_ref)) or expect_ref == deny_ref:
            raise DrillRefused("hosted-test needs distinct 20-letter --expect-ref and --deny-ref")
        if deny_ref in url:
            raise DrillRefused("source URL contains the production ref")
        problems = pooler_url_problems("OWNER_URL_SESSION", url, expect_ref)
        if problems:
            raise DrillRefused("hosted-test source: " + "; ".join(problems))
    elif label == "production":
        _guard(url, CHE_DO_PRODUCTION, env)
    else:
        raise DrillRefused(f"unknown source label {label!r}")


def plan(label: str, source_url: str, target_url, env, *, expect_ref: str, deny_ref: str) -> str:
    check_source(label, source_url, env, expect_ref=expect_ref, deny_ref=deny_ref)
    if target_url is None:
        return "dump"
    if label == "production":
        raise DrillRefused("production is dump-only: its rows are never restored by this tool")
    check_target(target_url, source_url, env)
    return "drill"


def libpq(url: str):
    """(URL without password, child env with PGPASSWORD and no libpq target overrides)."""
    u = urlsplit(url.replace("postgresql+psycopg2://", "postgresql://")
                    .replace("postgresql+psycopg://", "postgresql://"))
    netloc = u.hostname or ""
    if ":" in netloc:  # IPv6 literal, e.g. ::1 (agy #250)
        netloc = f"[{netloc}]"
    if u.username:
        netloc = f"{u.username}@{netloc}"
    if u.port:
        netloc = f"{netloc}:{u.port}"
    child = {k: v for k, v in os.environ.items() if k not in LIBPQ_TARGET_VARS}
    child["PGPASSWORD"] = unquote(u.password or "")
    return urlunsplit((u.scheme, netloc, u.path, u.query, "")), child


def compare(src: dict, dst: dict) -> list:
    out = []
    if src["alembic"] != dst["alembic"]:
        out.append(f"alembic revision {dst['alembic']!r} != source {src['alembic']!r}")
    for t in sorted(set(src["tables"]) | set(dst["tables"])):
        if t not in dst["tables"]:
            out.append(f"table {t} missing after restore")
        elif t not in src["tables"]:
            out.append(f"table {t} not in source")
        elif src["tables"][t] != dst["tables"][t]:
            out.append(f"table {t}: {dst['tables'][t]} rows, source {src['tables'][t]}")
    return out


def _state(cur) -> dict:
    from psycopg import sql
    cur.execute("select tablename from pg_tables where schemaname = 'public' order by 1")
    tables = {}
    for (t,) in cur.fetchall():
        cur.execute(sql.SQL("select count(*) from public.{}").format(sql.Identifier(t)))
        tables[t] = cur.fetchone()[0]
    alembic = None
    if "alembic_version" in tables:
        cur.execute("select version_num from public.alembic_version")
        alembic = ",".join(sorted(r[0] for r in cur.fetchall()))
    return {"alembic": alembic, "tables": tables}


def _connect(url: str):
    import psycopg
    dsn, child = libpq(url)
    return psycopg.connect(dsn, password=child["PGPASSWORD"], connect_timeout=15)


def _run(argv, child) -> None:
    r = subprocess.run(argv, env=child, capture_output=True, text=True)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        raise RuntimeError(f"{Path(argv[0]).name} exited {r.returncode}: {' | '.join(tail)}")


def _tool(pg_bin: str, name: str) -> str:
    path = shutil.which(name, path=pg_bin) if pg_bin else shutil.which(name)
    if not path:
        raise DrillRefused(f"{name} not found (use --pg-bin)")
    return path


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def dump(source_url: str, dump_file: Path, pg_bin: str) -> dict:
    """Snapshot state and pg_dump of exactly that snapshot."""
    import psycopg
    dsn, child = libpq(source_url)
    with _connect(source_url) as conn:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("select pg_export_snapshot(), current_database()")
            snapshot, db = cur.fetchone()
            state = _state(cur)
            state["identity"] = (_system_id(cur), db)
            _run([_tool(pg_bin, "pg_dump"), "--format=custom", "--schema=public",
                  f"--snapshot={snapshot}", f"--file={dump_file}", f"--dbname={dsn}"], child)
        conn.rollback()
    os.chmod(dump_file, 0o600)
    return state


def _system_id(cur):
    """Cluster identifier, or None when the role may not read it. A SAVEPOINT keeps the
    surrounding transaction (on the source: the one that exported the snapshot) alive when
    the query is refused (Codex #250 re-review)."""
    cur.execute("savepoint drill_sysid")
    try:
        cur.execute("select system_identifier::text from pg_control_system()")
        value = cur.fetchone()[0]
    except Exception:
        cur.execute("rollback to savepoint drill_sysid")
        return None
    cur.execute("release savepoint drill_sysid")
    return value


def dump_tables(dump_file: Path, pg_bin: str) -> set:
    r = subprocess.run([_tool(pg_bin, "pg_restore"), "--list", str(dump_file)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"pg_restore --list failed: {r.stderr.strip()[-200:]}")
    out = set()
    for line in r.stdout.splitlines():
        parts = line.split()
        if " TABLE DATA public " in line and len(parts) >= 7:
            out.add(parts[6])
    return out


def _schema_object_count(cur, schema: str = "public") -> int:
    """Rows in EVERY pg_catalog table that has an oid `*namespace` column pointing at `schema`:
    text-search dictionaries, operator classes and families, statistics objects, extensions...
    no hand-kept list to fall behind (Codex #250 re-review 2)."""
    cur.execute("select c.relname, a.attname from pg_attribute a"
                " join pg_class c on c.oid = a.attrelid"
                " where c.relnamespace = 'pg_catalog'::regnamespace and c.relkind = 'r'"
                "   and a.attnum > 0 and a.atttypid = 'oid'::regtype and a.attname like '%%namespace'")
    total = 0
    for rel, att in cur.fetchall():
        # Names come from pg_catalog itself; quoted as identifiers all the same.
        cur.execute(f'select count(*) from pg_catalog."{rel}" where "{att}" = %s::regnamespace', (schema,))
        total += cur.fetchone()[0]
    return total


def restore(target_url: str, dump_file: Path, pg_bin: str, env, source_identity=None,
            approved_target_id=None) -> None:
    with _connect(target_url) as conn, conn.cursor() as cur:
        # Any object in public counts: tables, sequences, views, indexes, functions, types.
        cur.execute("select current_database(), "
                    "(select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace"
                    "   where n.nspname = 'public')"
                    " + (select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace"
                    "   where n.nspname = 'public')"
                    " + (select count(*) from pg_type t join pg_namespace n on n.oid = t.typnamespace"
                    "   where n.nspname = 'public' and t.typtype in ('e', 'd', 'r'))"
                    " + (select count(*) from pg_collation x join pg_namespace n on n.oid = x.collnamespace"
                    "   where n.nspname = 'public')"
                    " + (select count(*) from pg_operator x join pg_namespace n on n.oid = x.oprnamespace"
                    "   where n.nspname = 'public')"
                    " + (select count(*) from pg_conversion x join pg_namespace n on n.oid = x.connamespace"
                    "   where n.nspname = 'public')"
                    " + (select count(*) from pg_ts_config x join pg_namespace n on n.oid = x.cfgnamespace"
                    "   where n.nspname = 'public'), "
                    "exists (select 1 from pg_roles where rolname = any(%s))",
                    (list(HOSTED_MARKER_ROLES),))
        live_db, n, hosted = cur.fetchone()
        n += _schema_object_count(cur)
        identity = (_system_id(cur), live_db)
    _guard(target_url, CHE_DO_TEST, env, live_db_name=live_db)
    if hosted:
        raise DrillRefused("restore target is a Supabase-managed server (tunnel?); refusing")
    if identity[0] is None:
        # A local disposable server always lets its owner read this; without it the drill
        # cannot prove the target is not the source behind a tunnel (Codex #250 re-review).
        raise DrillRefused("cannot read the target cluster identifier (pg_control_system); refusing")
    if not approved_target_id or identity[0] != str(approved_target_id):
        # Loopback is not proof of a local server (a port forward looks the same). The operator
        # names the disposable cluster by its identifier; anything else is refused (Codex #250).
        raise DrillRefused("restore target cluster is not the approved one (--target-cluster-id)")
    if source_identity and identity[0] and identity == tuple(source_identity):
        raise DrillRefused("restore target is physically the source database")
    if n:
        raise DrillRefused(f"restore target is not empty ({n} objects in public); "
                           "use a new empty *_test database")
    dsn, child = libpq(target_url)
    toc = subprocess.run([_tool(pg_bin, "pg_restore"), "--list", str(dump_file)],
                         capture_output=True, text=True, check=True).stdout
    # Derived files live in a fresh private directory (mkdtemp: exclusive, 0700): a pre-created
    # or swapped symlink beside the dump cannot redirect the plaintext SQL (Codex V9.5 re-review).
    work = Path(tempfile.mkdtemp(prefix=".drill-", dir=dump_file.parent))
    use_list, guard, script = work / "list.toc", work / "guard.sql", work / "restore.sql"
    try:
        with use_list.open("x", encoding="utf-8") as f:
            f.write(without_public_schema(toc))
        with guard.open("x", encoding="utf-8") as f:
            f.write(binding_guard_sql(str(approved_target_id), live_db))
        # The checks above ran on their own connection; a port forward or listener can change
        # before the next one opens (Codex V9.5 P1). So the write happens in ONE psql session
        # and ONE transaction that first re-checks cluster id, database name, Supabase markers
        # and emptiness itself: if the server changed, the guard raises and nothing is written.
        _run([_tool(pg_bin, "pg_restore"), "--no-owner", "--no-acl", f"--use-list={use_list}",
              f"--file={script}", str(dump_file)], child)
        if script.is_file():  # absent only when _run is stubbed; psql then fails on it anyway
            script.write_text(version_portable(script.read_text(encoding="utf-8")), encoding="utf-8")
        _run([_tool(pg_bin, "psql"), "--no-psqlrc", "--quiet", "--set=ON_ERROR_STOP=1",
              "--single-transaction", f"--file={guard}", f"--file={script}",
              f"--dbname={dsn}"], child)
    finally:
        shutil.rmtree(work, ignore_errors=True)


TT_LINE = "SET transaction_timeout = 0;"


def version_portable(sql: str) -> str:
    """pg_restore >= 17 rendering to --file cannot see the target server, so it always emits
    `SET transaction_timeout = 0;`, which servers before 17 reject (CI, PG16). Connected
    restores skipped it by version. Decide in the writing session itself, in plain SQL: from
    pg_restore 17.6 the script opens with `\\restrict`, which forbids psql meta-commands such as
    `\\if` (CI f746c12). Only this exact line is touched."""
    return "\n".join(TT_PORTABLE if line == TT_LINE else line for line in sql.split("\n"))


TT_PORTABLE = ("DO $drill_tt$ BEGIN IF current_setting('server_version_num')::int >= 170000 THEN "
               "EXECUTE 'SET transaction_timeout = 0'; END IF; END $drill_tt$;")


def binding_guard_sql(approved_target_id: str, live_db: str) -> str:
    """Runs first inside the restore transaction, on the connection that writes."""
    if not approved_target_id.isdigit():
        raise DrillRefused("--target-cluster-id must be the numeric system_identifier")
    roles = ", ".join("'" + r.replace("'", "''") + "'" for r in sorted(HOSTED_MARKER_ROLES))
    db = live_db.replace("'", "''")
    return f"""DO $drill_guard$
DECLARE n bigint := 0; c bigint; r record;
BEGIN
  IF current_database() <> '{db}' THEN
    RAISE EXCEPTION 'drill guard: connected database is not the checked one';
  END IF;
  IF (SELECT system_identifier::text FROM pg_control_system()) IS DISTINCT FROM '{approved_target_id}' THEN
    RAISE EXCEPTION 'drill guard: cluster is not the approved one';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ({roles})) THEN
    RAISE EXCEPTION 'drill guard: Supabase-managed server';
  END IF;
  FOR r IN SELECT cl.relname, a.attname FROM pg_attribute a JOIN pg_class cl ON cl.oid = a.attrelid
           WHERE cl.relnamespace = 'pg_catalog'::regnamespace AND cl.relkind = 'r' AND a.attnum > 0
             AND a.atttypid = 'oid'::regtype AND a.attname LIKE '%namespace' LOOP
    EXECUTE format('SELECT count(*) FROM pg_catalog.%I WHERE %I = %L::regnamespace',
                   r.relname, r.attname, 'public') INTO c;
    n := n + c;
  END LOOP;
  IF n <> 0 THEN
    RAISE EXCEPTION 'drill guard: public is not empty';
  END IF;
END
$drill_guard$;
"""


def without_public_schema(toc: str) -> str:
    """`pg_dump --schema=public` emits CREATE SCHEMA public, which every new database
    already has; drop that one TOC entry (its COMMENT too) and keep everything else."""
    return "".join(line for line in toc.splitlines(keepends=True)
                   if not re.search(r"\b(SCHEMA|COMMENT) - (SCHEMA )?public\b", line))


def target_state(target_url: str) -> dict:
    with _connect(target_url) as conn, conn.cursor() as cur:
        return _state(cur)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source-label", required=True, choices=LABELS)
    p.add_argument("--source-env", required=True, help="name of the env var holding the source URL")
    p.add_argument("--target-env", help="name of the env var holding the restore target URL")
    p.add_argument("--target-cluster-id", default="",
                   help="system_identifier of the disposable target cluster "
                        "(select system_identifier from pg_control_system(), run on that server)")
    p.add_argument("--expect-ref", default="")
    p.add_argument("--deny-ref", default="")
    p.add_argument("--out", required=True, help="directory outside the repository")
    p.add_argument("--pg-bin", default="", help="directory with pg_dump/pg_restore")
    a = p.parse_args(argv)
    env = os.environ
    dump_file = None
    try:
        pg = libpq_target_vars_set()
        if pg:  # psycopg reads them from this process even when the URL names a host (agy #250)
            raise DrillRefused(f"libpq target variables are set: {pg}; unset them")
        if a.source_env == "DATABASE_URL" or a.target_env == "DATABASE_URL":
            raise DrillRefused("DATABASE_URL is the running app's database; name a dedicated env var")
        source_url = env.get(a.source_env) or ""
        target_url = (env.get(a.target_env) or "") if a.target_env else None
        if not source_url or target_url == "":
            raise DrillRefused("source/target env var is empty")
        out = Path(a.out).resolve()
        if out == REPO_ROOT or REPO_ROOT in out.parents:
            raise DrillRefused("--out is inside the repository; dumps hold personal data")
        mode = plan(a.source_label, source_url, target_url, env,
                    expect_ref=a.expect_ref, deny_ref=a.deny_ref)
        out.mkdir(parents=True, exist_ok=True)
        # Unique and reserved with O_EXCL: a second run in the same second must never replace
        # an earlier dump or its report (Codex V9.5 P2).
        dump_file = out / (f"studymap-{a.source_label}-{time.strftime('%Y%m%d-%H%M%S')}"
                           f"-{secrets.token_hex(4)}.dump")
        os.close(os.open(dump_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        report = {"mode": mode, "source_label": a.source_label, "source": sanitize(source_url),
                  "source_ref": source_ref(source_url), "dump_file": dump_file.name}
        print(f"[drill] {mode}: source {a.source_label} {sanitize(source_url)}")

        t0 = time.monotonic()
        src = dump(source_url, dump_file, a.pg_bin)
        report.update(dump_seconds=round(time.monotonic() - t0, 2),
                      dump_bytes=dump_file.stat().st_size, dump_sha256=_sha256(dump_file),
                      alembic=src["alembic"], tables=len(src["tables"]),
                      rows=sum(src["tables"].values()))
        problems = [f"table {t} has no data entry in the dump"
                    for t in sorted(set(src["tables"]) - dump_tables(dump_file, a.pg_bin))]
        if mode == "drill" and problems:
            report["restore_skipped"] = "dump failed its table-of-contents check"
        elif mode == "drill":
            report["target"] = sanitize(target_url)
            t1 = time.monotonic()
            restore(target_url, dump_file, a.pg_bin, env, src.get("identity"), a.target_cluster_id)
            report["restore_seconds"] = round(time.monotonic() - t1, 2)
            t2 = time.monotonic()
            problems += compare(src, target_state(target_url))
            report["verify_seconds"] = round(time.monotonic() - t2, 2)
        report["problems"] = problems
        report["result"] = "PASS" if not problems else "FAIL"
        with dump_file.with_suffix(".json").open("x", encoding="utf-8") as f:
            f.write(json.dumps(report, indent=2))
        for k in ("alembic", "tables", "rows", "dump_bytes", "dump_seconds", "restore_seconds",
                  "verify_seconds", "result"):
            if k in report:
                print(f"[drill] {k}: {report[k]}")
        for line in problems:
            print(f"[drill] problem: {line}")
        return 0 if not problems else 1
    except DrillRefused as e:
        print(f"[drill] REFUSED: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # tool failure: no URL in the message (libpq errors omit passwords)
        print(f"[drill] FAILED: {type(e).__name__}: {e}", file=sys.stderr)
        _mark_incomplete(dump_file, f"{type(e).__name__}")
        return 1


def _mark_incomplete(dump_file, why: str) -> None:
    """A run that raised must not leave a `.dump` that looks like a finished one (Codex V9.5 P3)."""
    if dump_file is None or not dump_file.exists():
        return
    dump_file.replace(dump_file.with_suffix(".dump.incomplete"))
    failed = dump_file.with_suffix(".FAILED.json")
    if not failed.exists():
        failed.write_text(json.dumps({"result": "ERROR", "error": why,
                                      "dump_file": dump_file.name + ".incomplete"}), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
