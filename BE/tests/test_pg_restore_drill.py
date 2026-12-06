"""Fail-closed target/source rules of scripts.pg_restore_drill (no database needed)."""
import json

from pathlib import Path

import pytest

from scripts import pg_restore_drill as d

PW = "s3cr3t-pw"
PROD_HOST = "aws-1-ap-southeast-1.pooler.supabase.com"
TEST_REF, PROD_REF = "abcdefghijklmnopqrst", "zyxwvutsrqponmlkjihg"
LOCAL_SRC = f"postgresql://owner:{PW}@127.0.0.1:55500/app_test"
LOCAL_DST = f"postgresql://owner:{PW}@127.0.0.1:55500/gate1_restore_test"


def env(**kw):
    base = {"ALEMBIC_PRODUCTION_HOST": PROD_HOST, "ALEMBIC_PRODUCTION_DB": "postgres"}
    base.update(kw)
    return base


@pytest.mark.parametrize("url,why", [
    (f"postgresql://owner:{PW}@db.example.com:5432/x_test", "not loopback"),
    (f"postgresql://owner:{PW}@db:5432/x_test", "docker service name is not loopback"),
    (f"postgresql://owner:{PW}@127.0.0.1:55500/app", "no _test suffix"),
    (f"postgresql://owner:{PW}@127.0.0.1:55500/x_test?host={PROD_HOST}", "query moves target"),
    (f"postgresql://postgres.{PROD_REF}:{PW}@{PROD_HOST}:5432/postgres", "production pooler"),
])
def test_restore_target_refused(url, why):
    with pytest.raises(d.DrillRefused) as e:
        d.check_target(url, LOCAL_SRC, env())
    assert PW not in str(e.value), why


def test_restore_target_equal_to_source_refused():
    with pytest.raises(d.DrillRefused):
        d.check_target(LOCAL_DST, LOCAL_DST, env())


def test_restore_target_equal_to_database_url_refused():
    with pytest.raises(d.DrillRefused):
        d.check_target(LOCAL_DST, LOCAL_SRC, env(DATABASE_URL=LOCAL_DST))


def test_local_target_accepted():
    d.check_target(LOCAL_DST, LOCAL_SRC, env())


def test_local_test_source():
    d.check_source("local-test", LOCAL_SRC, env(), expect_ref="", deny_ref="")
    with pytest.raises(d.DrillRefused, match="must be loopback"):
        d.check_source("local-test", f"postgresql://o:{PW}@10.0.0.5:5432/app_test", env(),
                       expect_ref="", deny_ref="")


def test_hosted_test_source_needs_distinct_refs_and_pooler_owner():
    good = f"postgresql://postgres.{TEST_REF}:{PW}@{PROD_HOST}:5432/postgres"
    d.check_source("hosted-test", good, env(), expect_ref=TEST_REF, deny_ref=PROD_REF)
    for expect, deny in [("", PROD_REF), (TEST_REF, ""), (TEST_REF, TEST_REF)]:
        with pytest.raises(d.DrillRefused, match="distinct 20-letter"):
            d.check_source("hosted-test", good, env(), expect_ref=expect, deny_ref=deny)
    prod = f"postgresql://postgres.{PROD_REF}:{PW}@{PROD_HOST}:5432/postgres"
    with pytest.raises(d.DrillRefused, match="contains the production ref") as e:
        d.check_source("hosted-test", prod, env(), expect_ref=TEST_REF, deny_ref=PROD_REF)
    assert PW not in str(e.value)
    with pytest.raises(d.DrillRefused):  # transaction pooler cannot hold the exported snapshot
        d.check_source("hosted-test", good.replace(":5432", ":6543"), env(),
                       expect_ref=TEST_REF, deny_ref=PROD_REF)


def test_production_source_must_match_declared_target():
    url = f"postgresql://postgres.{PROD_REF}:{PW}@{PROD_HOST}:5432/postgres"
    d.check_source("production", url, env(), expect_ref="", deny_ref="")
    with pytest.raises(d.DrillRefused):
        d.check_source("production", url, {}, expect_ref="", deny_ref="")
    with pytest.raises(d.DrillRefused):
        d.check_source("production", url.replace("/postgres", "/other"), env(),
                       expect_ref="", deny_ref="")


def test_production_source_is_dump_only(tmp_path):
    url = f"postgresql://postgres.{PROD_REF}:{PW}@{PROD_HOST}:5432/postgres"
    with pytest.raises(d.DrillRefused):
        d.plan("production", url, LOCAL_DST, env(), expect_ref="", deny_ref="")
    assert d.plan("production", url, None, env(), expect_ref="", deny_ref="") == "dump"
    assert d.plan("local-test", LOCAL_SRC, LOCAL_DST, env(), expect_ref="", deny_ref="") == "drill"


def test_ipv6_loopback_dsn_is_bracketed():
    dsn, _ = d.libpq(f"postgresql://owner:{PW}@[::1]:55500/x_test")
    assert dsn == "postgresql://owner@[::1]:55500/x_test"


def test_libpq_target_variables_in_process_env_refuse(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PGHOST", "somewhere.example.com")
    monkeypatch.setenv("DRILL_SRC", LOCAL_SRC)
    assert d.main(["--source-label", "local-test", "--source-env", "DRILL_SRC",
                   "--out", str(tmp_path)]) == 2
    assert "libpq target variables are set" in capsys.readouterr().err


def test_libpq_env_split_never_puts_password_in_argv():
    dsn, child = d.libpq(LOCAL_SRC)
    assert PW not in dsn and child["PGPASSWORD"] == PW


def test_compare_reports_every_difference():
    src = {"alembic": "r2", "tables": {"a": 3, "b": 1}}
    assert d.compare(src, {"alembic": "r2", "tables": {"a": 3, "b": 1}}) == []
    problems = d.compare(src, {"alembic": "r1", "tables": {"a": 2, "c": 0}})
    assert len(problems) == 4  # alembic, a count, b missing, c extra


def test_toc_filter_drops_only_the_public_schema_entry():
    toc = "".join(line + "\n" for line in [
        "; header",
        "5; 2615 2200 SCHEMA - public pg_database_owner",
        "4000; 0 0 COMMENT - SCHEMA public pg_database_owner",
        "220; 1259 16390 TABLE public users owner",
        "3500; 0 16390 TABLE DATA public users owner",
        "230; 1259 16400 TABLE public public_notes owner",
    ])
    out = d.without_public_schema(toc)
    assert "SCHEMA - public" not in out and "COMMENT - SCHEMA public" not in out
    assert len(out.splitlines()) == 4 and "TABLE public public_notes" in out


# ---- execution paths (Codex #250 P3): fake connection / subprocess, no database ----

@pytest.mark.parametrize("url", [
    f"postgresql://owner@127.0.0.1:55500/x_test?password={PW}",
    f"postgresql://owner:{PW}@127.0.0.1:55500/x_test?options=-c%20search_path%3Devil",
])
def test_urls_with_unsafe_query_keys_are_refused(url):
    with pytest.raises(d.DrillRefused) as e:
        d.plan("local-test", url, None, env(), expect_ref="", deny_ref="")
    assert PW not in str(e.value)
    with pytest.raises(d.DrillRefused):
        d.check_target(url, LOCAL_SRC, env())
    prod = f"postgresql://postgres.{PROD_REF}:{PW}@{PROD_HOST}:5432/postgres?sslpassword={PW}"
    with pytest.raises(d.DrillRefused):
        d.check_source("production", prod, env(), expect_ref="", deny_ref="")


def test_loopback_aliases_count_as_the_same_database():
    alias = LOCAL_DST.replace("127.0.0.1", "localhost")
    with pytest.raises(d.DrillRefused):
        d.check_target(LOCAL_DST, alias, env())
    with pytest.raises(d.DrillRefused):
        d.check_target(LOCAL_DST, LOCAL_SRC, env(DATABASE_URL=alias))


class FakeCursor:
    def __init__(self, row, sysid="111"):
        self.row, self.sysid, self.sql = row, sysid, []
        self.connection = self
        self.rolled_back = False

    def rollback(self):
        self.rolled_back = True

    def execute(self, q, params=None):
        self.sql.append(q)
        if "pg_control_system" in q and self.sysid is None:
            raise PermissionError("permission denied for function pg_control_system")

    def fetchone(self):
        if "pg_control_system" in self.sql[-1]:
            return (self.sysid,)
        if self.sql[-1].startswith("select count(*) from pg_catalog."):
            return (self.extra.get(self.sql[-1].split('"')[1], 0),)
        return self.row

    extra = {}  # pg_catalog table -> objects in public, for the generic sweep

    def fetchall(self):
        return [(rel, "x") for rel in self.extra]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn(FakeCursor):
    def cursor(self):
        return self.cur

    def __init__(self, cur):
        self.cur = cur


@pytest.fixture
def no_db(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(d, "_run", lambda argv, child: calls.append((argv, child)))
    monkeypatch.setattr(d, "_tool", lambda pg_bin, name: name)

    class R:
        stdout = "220; 1259 1 TABLE public users o\n"
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: R())

    def use(row, sysid="111"):
        monkeypatch.setattr(d, "_connect", lambda url: FakeConn(FakeCursor(row, sysid)))
        return calls
    f = tmp_path / "x.dump"
    f.write_bytes(b"x")
    return use, f


@pytest.mark.parametrize("row,source_identity,why", [
    (("gate1_restore_test", 3, False), None, "not empty"),
    (("other_test", 0, False), None, "live name differs from URL"),
    (("gate1_restore_test", 0, True), None, "Supabase-managed server"),
    (("gate1_restore_test", 0, False), ("111", "gate1_restore_test"), "physically the source"),
])
def test_restore_guards_run_before_any_write(no_db, row, source_identity, why):
    use, f = no_db
    calls = use(row)
    with pytest.raises(d.DrillRefused):
        d.restore(LOCAL_DST, f, "", env(), source_identity, "111")
    assert calls == [], why


def test_restore_is_one_transaction_without_owner_acl_or_password_in_argv(no_db):
    use, f = no_db
    calls = use(("gate1_restore_test", 0, False))
    d.restore(LOCAL_DST, f, "", env(), ("999", "app_test"), "111")
    (to_sql, child1), (write, child) = calls
    assert to_sql[0] == "pg_restore" and not any(a.startswith("--dbname") for a in to_sql)
    for flag in ("--no-owner", "--no-acl"):
        assert flag in to_sql
    assert any(a.startswith("--use-list=") for a in to_sql)
    # One session, one transaction: the guard file runs first, on the connection that writes.
    assert write[0] == "psql"
    for flag in ("--single-transaction", "--set=ON_ERROR_STOP=1", "--no-psqlrc"):
        assert flag in write
    files = [a.split("=", 1)[1] for a in write if a.startswith("--file=")]
    assert files[0].endswith("guard.sql") and files[1].endswith("restore.sql")
    # derived files sit in one private directory next to the dump, removed afterwards
    work = {str(Path(x).parent) for x in files} | {str(Path(a.split("=", 1)[1]).parent)
                                                   for a in to_sql if a.startswith("--file=")}
    assert len(work) == 1 and Path(work.pop()).parent == f.parent
    assert PW not in " ".join(to_sql + write) and child["PGPASSWORD"] == PW
    assert [x.name for x in f.parent.iterdir()] == [f.name]


def test_restore_ignores_symlinks_planted_beside_the_dump(no_db, tmp_path):
    use, f = no_db
    calls = use(("gate1_restore_test", 0, False))
    victim = tmp_path / "victim.txt"
    victim.write_text("keep", encoding="utf-8")
    planted = []
    for name in (f.with_suffix(".restore.sql"), f.with_suffix(".guard.sql"), f.with_suffix(".toc")):
        try:
            name.symlink_to(victim)
            planted.append(name)
        except OSError:
            pytest.skip("symlinks not permitted on this machine")
    d.restore(LOCAL_DST, f, "", env(), ("999", "app_test"), "111")
    (to_sql, _), _ = calls
    out = next(a.split("=", 1)[1] for a in to_sql if a.startswith("--file="))
    assert Path(out).parent != f.parent and not any(out == str(p) for p in planted)
    assert victim.read_text(encoding="utf-8") == "keep"


def test_transaction_timeout_runs_only_on_servers_that_know_it():
    sql = "SET statement_timeout = 0;\nSET transaction_timeout = 0;\nSET x = 'SET transaction_timeout = 0;';\n"
    out = d.version_portable(sql)
    lines = out.split("\n")
    assert lines[1] == d.TT_PORTABLE and lines[0] == "SET statement_timeout = 0;"
    assert "\\" not in d.TT_PORTABLE  # no psql meta-command: pg_restore >= 17.6 emits \restrict
    assert "server_version_num')::int >= 170000" in lines[1]
    assert lines[2] == "SET x = 'SET transaction_timeout = 0;';"  # the quoted one is untouched
    assert d.version_portable("SET a = 1;\n") == "SET a = 1;\n"


def test_binding_guard_checks_identity_name_markers_and_emptiness():
    sql = d.binding_guard_sql("7312", "gate1_restore_test")
    for needle in ("current_database() <> 'gate1_restore_test'", "IS DISTINCT FROM '7312'",
                   "pg_roles", "'%namespace'", "public is not empty"):
        assert needle in sql
    assert "o''x_test" in d.binding_guard_sql("1", "o'x_test")
    with pytest.raises(d.DrillRefused, match="numeric system_identifier"):
        d.binding_guard_sql("1' or '1'='1", "gate1_restore_test")


def test_same_second_runs_never_share_artifacts(monkeypatch, tmp_path):
    monkeypatch.setenv("DRILL_SRC", LOCAL_SRC)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(d.time, "strftime", lambda fmt: "20261205-120000")

    def fake_dump(url, path, pg_bin):
        assert path.exists() and path.stat().st_size == 0  # reserved, not someone else's
        path.write_bytes(b"dump")
        return {"alembic": "r1", "tables": {"users": 1}, "identity": ("1", "app_test")}
    monkeypatch.setattr(d, "dump", fake_dump)
    monkeypatch.setattr(d, "dump_tables", lambda f, b: {"users"})
    for _ in range(2):
        assert d.main(["--source-label", "local-test", "--source-env", "DRILL_SRC",
                       "--out", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob("*.dump"))) == 2 and len(list(tmp_path.glob("*.json"))) == 2


def test_failed_run_marks_its_dump_incomplete(monkeypatch, tmp_path):
    monkeypatch.setenv("DRILL_SRC", LOCAL_SRC)
    monkeypatch.setenv("DRILL_DST", LOCAL_DST)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    def fake_dump(url, path, pg_bin):
        path.write_bytes(b"dump")
        return {"alembic": "r1", "tables": {"users": 1}, "identity": ("1", "app_test")}

    def boom(*a):
        raise RuntimeError("psql exited 3")
    monkeypatch.setattr(d, "dump", fake_dump)
    monkeypatch.setattr(d, "dump_tables", lambda f, b: {"users"})
    monkeypatch.setattr(d, "restore", boom)
    rc = d.main(["--source-label", "local-test", "--source-env", "DRILL_SRC",
                 "--target-env", "DRILL_DST", "--target-cluster-id", "1", "--out", str(tmp_path)])
    assert rc == 1
    assert not list(tmp_path.glob("*.dump"))
    assert len(list(tmp_path.glob("*.dump.incomplete"))) == 1
    failed = json.loads(next(tmp_path.glob("*.FAILED.json")).read_text(encoding="utf-8"))
    assert failed["result"] == "ERROR"


def test_main_skips_restore_when_the_dump_lacks_a_table(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRILL_SRC", LOCAL_SRC)
    monkeypatch.setenv("DRILL_DST", LOCAL_DST)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    def fake_dump(url, path, pg_bin):
        path.write_bytes(b"dump")
        return {"alembic": "r1", "tables": {"users": 2, "documents": 1}, "identity": ("1", "app_test")}
    restored = []
    monkeypatch.setattr(d, "dump", fake_dump)
    monkeypatch.setattr(d, "dump_tables", lambda f, b: {"users"})
    monkeypatch.setattr(d, "restore", lambda *a: restored.append(a))
    rc = d.main(["--source-label", "local-test", "--source-env", "DRILL_SRC",
                 "--target-env", "DRILL_DST", "--target-cluster-id", "1", "--out", str(tmp_path)])
    out = capsys.readouterr()
    assert rc == 1 and restored == []
    report = next(tmp_path.glob("*.json")).read_text(encoding="utf-8")
    assert PW not in out.out + out.err + report
    assert "documents has no data entry" in report


def test_denied_system_id_keeps_the_snapshot_transaction():
    cur = FakeCursor(None, sysid=None)
    assert d._system_id(cur) is None
    assert cur.rolled_back is False  # the exporting transaction is still open
    assert cur.sql[-1] == "rollback to savepoint drill_sysid"
    ok = FakeCursor(None, sysid="42")
    assert d._system_id(ok) == "42" and ok.sql[-1] == "release savepoint drill_sysid"


def test_restore_refuses_a_target_without_readable_identity(no_db):
    use, f = no_db
    calls = use(("gate1_restore_test", 0, False), sysid=None)
    with pytest.raises(d.DrillRefused, match="cannot read the target cluster identifier"):
        d.restore(LOCAL_DST, f, "", env(), ("999", "app_test"), "111")
    assert calls == []


@pytest.mark.parametrize("approved", [None, "", "222"])
def test_restore_refuses_a_cluster_that_is_not_the_approved_one(no_db, approved):
    # a loopback port forward to another cluster: readable id, empty *_test database
    use, f = no_db
    calls = use(("gate1_restore_test", 0, False))
    with pytest.raises(d.DrillRefused, match="approved"):
        d.restore(LOCAL_DST, f, "", env(), ("999", "app_test"), approved)
    assert calls == []


def test_any_schema_owned_catalog_object_makes_the_target_non_empty(no_db, monkeypatch):
    use, f = no_db
    calls = use(("gate1_restore_test", 0, False))
    monkeypatch.setattr(FakeCursor, "extra", {"pg_ts_dict": 1, "pg_opfamily": 0})
    with pytest.raises(d.DrillRefused, match="not empty"):
        d.restore(LOCAL_DST, f, "", env(), ("999", "app_test"), "111")
    assert calls == []


@pytest.mark.parametrize("args,env_patch,why", [
    (["--source-env", "DATABASE_URL"], {"DATABASE_URL": LOCAL_SRC}, "DATABASE_URL is the running app"),
    (["--source-env", "DRILL_SRC", "--target-env", "DATABASE_URL"], {"DATABASE_URL": LOCAL_DST}, "DATABASE_URL is the running app"),
    (["--source-env", "DRILL_EMPTY"], {"DRILL_EMPTY": ""}, "env var is empty"),
    (["--source-env", "DRILL_SRC", "--target-env", "DRILL_EMPTY"], {"DRILL_EMPTY": ""}, "env var is empty"),
])
def test_main_refuses_before_touching_any_database(monkeypatch, tmp_path, capsys, args, env_patch, why):
    """agy #250 P2: guards in main() exit 2 and never reach dump/restore."""
    monkeypatch.setenv("DRILL_SRC", LOCAL_SRC)
    for k, v in env_patch.items():
        monkeypatch.setenv(k, v)
    touched = []
    monkeypatch.setattr(d, "dump", lambda *a, **k: touched.append("dump"))
    monkeypatch.setattr(d, "restore", lambda *a, **k: touched.append("restore"))
    monkeypatch.setattr(d, "_connect", lambda *a, **k: touched.append("connect"))
    rc = d.main(["--source-label", "local-test", *args, "--target-cluster-id", "1", "--out", str(tmp_path)])
    assert rc == 2 and touched == [], why
    assert why in capsys.readouterr().err


def test_main_refuses_an_out_dir_inside_the_repository(monkeypatch):
    monkeypatch.setenv("DRILL_SRC", LOCAL_SRC)
    touched = []
    monkeypatch.setattr(d, "dump", lambda *a, **k: touched.append("dump"))
    rc = d.main(["--source-label", "local-test", "--source-env", "DRILL_SRC",
                 "--out", str(d.REPO_ROOT / "BE" / "dumps")])
    assert rc == 2 and touched == []


def test_unknown_source_label_is_refused():
    with pytest.raises(d.DrillRefused, match="unknown source label"):
        d.check_source("staging", LOCAL_SRC, env(), expect_ref="", deny_ref="")


def test_missing_pg_tool_is_refused(tmp_path):
    with pytest.raises(d.DrillRefused, match="not found"):
        d._tool(str(tmp_path), "pg_dump")


@pytest.mark.parametrize("url,ref", [
    ("postgresql://postgres.abcdefghijklmnopqrst:pw@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres", "abcdefghijklmnopqrst"),
    ("postgresql://postgres:pw@db.abcdefghijklmnopqrst.supabase.co:5432/postgres", "abcdefghijklmnopqrst"),
    ("postgresql://postgres.abcdefghijklmnopqrst:pw@evil.example:5432/postgres", ""),
    ("postgresql://postgres:pw@127.0.0.1:5432/x_test", ""),
    ("postgresql://other.abcdefghijklmnopqrst:pw@aws-0-x.pooler.supabase.com:6543/postgres", ""),
    ("", ""),
])
def test_source_ref_names_the_project_and_never_a_secret(url, ref):
    assert d.source_ref(url) == ref
    assert "pw" not in d.source_ref(url)
