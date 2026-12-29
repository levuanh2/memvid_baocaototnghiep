"""M1 common-cutoff restore rehearsal: every store back to one cutoff, read through the app.

Synthetic data and disposable targets only: a loopback PostgreSQL cluster made with
``initdb``, a throwaway EC2-style data directory captured and restored by the unchanged
``scripts/backup.sh`` and ``scripts/restore.sh``, and a local directory standing in for the
Supabase bucket. The stand-in is labelled as such: it is **not** Supabase Storage evidence.

The app's own code writes the data (``users_store``, ``documents.repository``,
``jobs_store``, ``conversation.store``) and the app's own Flask routes read it back
(``GET /api/documents``, ``GET /api/jobs/<id>``, ``GET /conversations/<id>/messages``) with
a bearer token minted by ``make_token``; each app call runs in a fresh process bound to the
target it is meant to read.

The harness is the only writer, so the cutoff is declared while no writer runs. That claim
is not trusted: each receipt records the store's fingerprint at the end of its capture, and
the gate refuses when any store moved. See ``tests/_m1_common_cutoff.py`` for the gate and
``docs/release/m1/COMMON-CUTOFF-RESTORE.md`` for what this does and does not show.

Not covered: Supabase Storage itself, hosted PostgreSQL, containers and compose, the WAL gap
of the checkpoints bind mount (M1-RB-01, strict xfail elsewhere), Redis, RTO/RPO, and any
code rollback (cross-version rollback stays blocked).
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests import _m1_common_cutoff as cc
from tests import _m1_release as m1

pytestmark = pytest.mark.timeout(600)

BE_ROOT = Path(__file__).resolve().parents[1]
MARK_A = "00000000-0000-4000-8000-0000000000a1"   # written before the cutoff
MARK_B = "00000000-0000-4000-8000-0000000000b2"   # written after every capture
MARK_W = "00000000-0000-4000-8000-0000000000c3"   # written while a capture was open
SOURCE_DB = "m1cut_source_test"

APP_OPS = """\
# Test-only: one app operation per process, on the disposable targets named in the env.
import json, secrets, sys
op = sys.argv[1]
if op == "user":
    from app.domains.auth import users_store
    u = users_store.create_user(sys.argv[2], secrets.token_hex(16), display_name="M1 synthetic")
    print(json.dumps({"user_id": u["user_id"], "token_version": u["token_version"]}))
elif op in ("write", "write_doc"):
    marker, uid = sys.argv[2], sys.argv[3]
    from app.domains.documents import repository
    repository.create(document_id=marker, filename=marker + ".txt", file_type="txt",
                      file_path="synthetic/m1-cutoff/" + marker + ".txt", user_id=uid)
    if op == "write":
        from app.domains.jobs import jobs_store
        jobs_store.create_job(marker, "summary", status="done", user_id=uid)
        from app.domains.conversation import store
        store.ensure_conversation(marker, user_id=uid)
        store.append_message(marker, "user", "synthetic " + marker, user_id=uid)
    print(json.dumps({"written": marker, "op": op}))
elif op == "read":
    uid, tv, a, b = sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]
    from app.domains.auth.tokens import make_token
    import app.main as main
    c = main.app.test_client()
    h = {"Authorization": "Bearer " + make_token({"user_id": uid, "token_version": tv})}
    out = {}
    r = c.get("/api/documents", headers=h)
    docs = (r.get_json(silent=True) or {}).get("documents") if r.status_code == 200 else None
    out["documents"] = {"status": r.status_code,
                        "ids": None if docs is None else [d.get("document_id") or d.get("id") for d in docs]}
    out["documents_anonymous"] = c.get("/api/documents").status_code
    for m in (a, b):
        out["job_" + m] = c.get("/api/jobs/" + m, headers=h).status_code
        r = c.get("/conversations/" + m + "/messages", headers=h)
        msgs = (r.get_json(silent=True) or {}).get("messages") or []
        out["conv_" + m] = {"status": r.status_code, "n": len(msgs)}
    print(json.dumps(out))
"""


class Rig:
    """The disposable source, its captures and fresh restore targets."""

    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.pg = m1.start_pg_cluster(tmp_path)
        self.src = m1.make_data_host(tmp_path / "src")
        (self.src.data / "memory" / "checkpoints.sqlite").touch()  # required bind-mount file
        self.objects = tmp_path / "objects-src"
        self.objects.mkdir()
        self.ops = tmp_path / "app_ops.py"
        self.ops.write_text(APP_OPS, encoding="utf-8")
        self.secret = secrets.token_hex(24)
        self.events: list = []
        self.targets: list = []
        self.pg.psql("postgres", f"CREATE DATABASE {SOURCE_DB}")

    # -- app calls --------------------------------------------------------------------
    def env(self, db: str, data: Path) -> dict:
        env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
        env.update({
            "TEST_DATABASE_URL": self.pg.url(db), "PYTEST_CURRENT_TEST": "m1-common-cutoff",
            "SKIP_DOTENV": "1", "PYTHONPATH": str(BE_ROOT), "PYTHONDONTWRITEBYTECODE": "1",
            "DATA_DIR": str(data), "JOBS_DB_PATH": str(data / "memory" / "jobs.sqlite"),
            "CONVERSATIONS_DB_PATH": str(data / "memory" / "conversations.sqlite"),
            "AUTH_PROTECT_APP_APIS": "true", "AUTH_SECRET": self.secret,
            "CONVERSATION_CONTEXT_ENABLED": "1", "HF_HUB_OFFLINE": "1",
            "SUPABASE_URL": "", "SUPABASE_SECRET_KEY": "", "JOBS_DATABASE_URL": "",
        })
        return env

    def app(self, db: str, data: Path, *args: str) -> dict:
        res = subprocess.run([sys.executable, str(self.ops), *args], cwd=BE_ROOT,
                             env=self.env(db, data), capture_output=True, text=True,
                             timeout=240, check=False)
        assert res.returncode == 0, f"app {args[0]} failed: {res.stderr[-2000:]}"
        return json.loads(res.stdout.strip().splitlines()[-1])

    def migrate(self) -> None:
        res = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BE_ROOT,
                             env=self.env(SOURCE_DB, self.src.data), capture_output=True,
                             text=True, timeout=240, check=False)
        assert res.returncode == 0, res.stderr[-2000:]

    def write(self, marker: str, uid: str, *, doc_only: bool = False) -> None:
        self.app(SOURCE_DB, self.src.data, "write_doc" if doc_only else "write", marker, uid)
        if not doc_only:
            (self.src.data / "input_docs" / f"{marker}.md").write_text(f"# {marker}\n",
                                                                       encoding="utf-8")
            (self.src.data / "index" / "index.json").write_text(
                json.dumps({"marker": marker}), encoding="utf-8")
            key = self.objects / "synthetic" / "m1-cutoff" / f"{marker}.txt"
            key.parent.mkdir(parents=True, exist_ok=True)
            key.write_text(f"synthetic upload {marker}\n", encoding="utf-8")
        self.events.append({"event": "write", "marker": marker, "doc_only": doc_only})

    # -- fingerprints, cutoff and captures --------------------------------------------
    def fingerprints(self) -> dict:
        return {"postgres": cc.pg_fingerprint(self.pg.psql, SOURCE_DB),
                "data_dir": cc.dir_fingerprint(self.src.data),
                "object_standin": cc.dir_fingerprint(self.objects)}

    def declare_cutoff(self) -> dict:
        cutoff = {"cutoff_id": str(uuid.uuid4()), "fingerprints": self.fingerprints(),
                  "quiescence": "harness is the only writer; none runs until the last capture"}
        self.events.append({"event": "cutoff", "cutoff_id": cutoff["cutoff_id"]})
        return cutoff

    def capture(self, store: str, cutoff: dict, label: str) -> dict:
        out = self.tmp / "captures" / label
        out.mkdir(parents=True, exist_ok=True)
        if store == "postgres":
            archive = out / "source.dump"
            res = subprocess.run([self.pg.tool("pg_dump"), "-h", "127.0.0.1", "-p", str(self.pg.port),
                                  "-U", "postgres", "--format=custom", "--schema=public",
                                  "-f", str(archive), SOURCE_DB],
                                 capture_output=True, text=True, timeout=120, check=False)
            assert res.returncode == 0, res.stderr
        elif store == "data_dir":
            before = set(self.src.backups.glob("memvid-data-*.tar.gz"))
            res = self.src.run("backup.sh")
            assert res.returncode == 0, res.stderr
            (made,) = set(self.src.backups.glob("memvid-data-*.tar.gz")) - before
            archive = out / made.name
            shutil.copy2(made, archive)
            shutil.copy2(made.with_name(made.name + ".sha256"), archive.with_name(made.name + ".sha256"))
        else:
            archive = out / "objects.tar.gz"
            cc.capture_dir(self.objects, archive)
        fp = self.fingerprints()[store]
        receipt = {"store": store, "cutoff_id": cutoff["cutoff_id"], "archive": str(archive),
                   "archive_sha256": cc.sha256_file(archive), "fingerprint_after_capture": fp}
        self.events.append({"event": "capture", "store": store, "label": label,
                            "cutoff_id": cutoff["cutoff_id"], "archive_sha256": receipt["archive_sha256"]})
        return receipt

    # -- restore into fresh targets ---------------------------------------------------
    def restore(self, receipts: dict, name: str) -> dict:
        n = len(self.targets)
        db = f"m1cut_t{n}_test"
        self.pg.psql("postgres", f"CREATE DATABASE {db} TEMPLATE template0")
        self.pg.psql(db, "DROP SCHEMA public")  # the dump recreates it
        res = subprocess.run([self.pg.tool("pg_restore"), "-h", "127.0.0.1", "-p", str(self.pg.port),
                              "-U", "postgres", "--no-owner", "--no-acl", "--exit-on-error",
                              "--single-transaction", "-d", db, receipts["postgres"]["archive"]],
                             capture_output=True, text=True, timeout=120, check=False)
        assert res.returncode == 0, res.stderr
        host = m1.make_data_host(self.tmp / f"target{n}")
        archive = Path(receipts["data_dir"]["archive"])
        shutil.copy2(archive, host.backups / archive.name)
        shutil.copy2(archive.with_name(archive.name + ".sha256"), host.backups / (archive.name + ".sha256"))
        res = host.run("restore.sh", str(host.backups / archive.name), "--yes")
        assert res.returncode == 0, res.stderr
        objects = self.tmp / f"objects-t{n}"
        cc.restore_dir(Path(receipts["object_standin"]["archive"]), objects)
        oid = self.pg.psql("postgres", f"SELECT oid FROM pg_database WHERE datname = '{db}'")
        target = {"scenario": name, "db": db, "oid": oid, "data": host.data, "objects": objects}
        self.targets.append(target)
        return target

    def restored_fingerprints(self, t: dict) -> dict:
        return {"postgres": cc.pg_fingerprint(self.pg.psql, t["db"]),
                "data_dir": cc.dir_fingerprint(t["data"]),
                "object_standin": cc.dir_fingerprint(t["objects"])}

    def stop(self) -> None:
        self.pg.stop()


def _now(receipts: dict) -> dict:
    return {s: cc.sha256_file(Path(r["archive"])) for s, r in receipts.items()}


@pytest.fixture()
def rig(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("initdb refuses to run as root; run the rehearsal as a normal user")
    r = Rig(tmp_path)
    try:
        yield r
    finally:
        r.stop()




def test_every_store_restores_to_one_cutoff_and_the_app_reads_it(rig, tmp_path):
    rig.migrate()
    user = rig.app(SOURCE_DB, rig.src.data, "user", "m1-cutoff@example.com")
    uid, tv = user["user_id"], user["token_version"]

    # Round 0: an earlier capture of the data directory, before marker A existed.
    cutoff0 = rig.declare_cutoff()
    stale = rig.capture("data_dir", cutoff0, "round0")

    # Marker A, then the common cutoff and one capture of every store.
    rig.write(MARK_A, uid)
    cutoff = rig.declare_cutoff()
    receipts = {s: rig.capture(s, cutoff, "round1") for s in cc.REQUIRED_STORES}

    # Marker B, written after every capture.
    rig.write(MARK_B, uid)

    # A cutoff whose PostgreSQL capture is taken after a write it did not stop (marker W).
    cutoff2 = rig.declare_cutoff()
    moved = {s: rig.capture(s, cutoff2, "round2") for s in ("data_dir", "object_standin")}
    rig.write(MARK_W, uid, doc_only=True)
    moved["postgres"] = rig.capture("postgres", cutoff2, "round2")

    # A copy of the stand-in archive, cut short after its receipt was written.
    changed = json.loads(json.dumps(receipts))
    cut = tmp_path / "captures" / "changed" / "objects.tar.gz"
    cut.parent.mkdir(parents=True)
    data = Path(receipts["object_standin"]["archive"]).read_bytes()
    cut.write_bytes(data[: len(data) // 2])
    changed["object_standin"]["archive"] = str(cut)

    cases = {
        "common_cutoff_admitted": (cutoff, receipts, {}),
        "neg_missing_receipt": (cutoff, {k: v for k, v in receipts.items() if k != "object_standin"}, {}),
        "neg_stale_archive": (cutoff, {**receipts, "data_dir": stale}, {}),
        "neg_write_during_capture": (cutoff2, moved, {}),
        "neg_archive_changed": (cutoff, changed, {}),
        "neg_write_after_restore": (cutoff, receipts, {"write_after_restore": True}),
    }
    ledger, outcomes = [], {}
    for name, (cut_, recs, opts) in cases.items():
        verdict = cc.decide(cut_, recs, _now(recs), None, None, MARK_A, MARK_B)
        restored = read = target = None
        if verdict["restore_allowed"]:
            target = rig.restore(recs, name)
            if opts.get("write_after_restore"):
                # A writer reaching the target before admission: B lands in the restored stores.
                rig.app(target["db"], target["data"], "write", MARK_B, uid)
            restored = rig.restored_fingerprints(target)
            read = rig.app(target["db"], target["data"], "read", uid, str(tv), MARK_A, MARK_B)
            verdict = cc.decide(cut_, recs, _now(recs), restored, read, MARK_A, MARK_B)
        if verdict["admitted"]:
            ledger.append({"scenario": name, "cutoff_id": cut_["cutoff_id"], "db": target["db"],
                           "oid": target["oid"],
                           "archives": {s: recs[s]["archive_sha256"] for s in cc.REQUIRED_STORES}})
        outcomes[name] = {"cutoff": cut_["cutoff_id"],
                          "receipts": {s: {k: v for k, v in r.items() if k != "archive"}
                                       for s, r in recs.items()},
                          "archive_sha256_now": _now(recs),
                          "verdict": verdict, "restored": restored, "read": read,
                          "target": None if target is None else
                          {"db": target["db"], "oid": target["oid"]}}

    # The source still holds A, B and W: no capture or restore changed it.
    src_docs = rig.pg.psql(SOURCE_DB, "SELECT id FROM documents ORDER BY id").splitlines()
    assert src_docs == sorted([MARK_A, MARK_B, MARK_W])

    report = {
        "kind": "m1-common-cutoff-restore", "synthetic": True,
        "object_store": "local directory stand-in, not Supabase Storage",
        "postgres": "loopback initdb cluster, not hosted PostgreSQL",
        "cutoffs": {"round0": cutoff0, "round1": cutoff, "round2": cutoff2},
        "markers": {"a": MARK_A, "b": MARK_B, "w": MARK_W},
        "source_documents_at_end": src_docs,
        "scenarios": outcomes, "ledger": ledger, "events": rig.events,
        "targets": [t["db"] for t in rig.targets],
        "harness_sha256": {p: cc.sha256_file(BE_ROOT / p) for p in
                           ("tests/test_m1_common_cutoff_restore.py", "tests/_m1_common_cutoff.py")},
    }
    out = os.environ.get("M1_COMMON_CUTOFF_REPORT")
    if out:
        Path(out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for name, want in cc.EXPECTED.items():
        got = outcomes[name]["verdict"]
        assert got["failures"] == want, (name, got)
        assert got["admitted"] is (not want), (name, got)
        if want and name != "neg_write_after_restore":
            assert outcomes[name]["target"] is None, f"{name} restored after a receipt failure"
    assert [e["scenario"] for e in ledger] == ["common_cutoff_admitted"]
    ok = outcomes["common_cutoff_admitted"]
    assert ok["restored"] == cutoff["fingerprints"]
    assert ok["read"]["documents"]["ids"] == [MARK_A]
    # Every restore used its own fresh target, never the source.
    assert len({t["db"] for t in rig.targets}) == len(rig.targets) == 2
    assert SOURCE_DB not in {t["db"] for t in rig.targets}
