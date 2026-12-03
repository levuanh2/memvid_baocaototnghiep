"""Fail-closed target/source rules of scripts.pg_restore_drill (no database needed)."""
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
    with pytest.raises(d.DrillRefused):
        d.check_source("local-test", f"postgresql://o:{PW}@10.0.0.5:5432/app_test", env(),
                       expect_ref="", deny_ref="")


def test_hosted_test_source_needs_distinct_refs_and_pooler_owner():
    good = f"postgresql://postgres.{TEST_REF}:{PW}@{PROD_HOST}:5432/postgres"
    d.check_source("hosted-test", good, env(), expect_ref=TEST_REF, deny_ref=PROD_REF)
    for expect, deny in [("", PROD_REF), (TEST_REF, ""), (TEST_REF, TEST_REF)]:
        with pytest.raises(d.DrillRefused):
            d.check_source("hosted-test", good, env(), expect_ref=expect, deny_ref=deny)
    prod = f"postgresql://postgres.{PROD_REF}:{PW}@{PROD_HOST}:5432/postgres"
    with pytest.raises(d.DrillRefused) as e:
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
