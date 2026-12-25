"""PostgreSQL lease store for the SEC-04 joined cases (test-only, stdlib + psql).

Same interface as `_sec04_publication_fixture.Store`, backed by a real local PostgreSQL
cluster (`_sec04_pg_cluster`). Every operation is one transaction run through `psql`;
values are passed as psql variables (`:'name'`), never spliced into SQL.

Locks are the design's (2c): a grant reads the document row `FOR SHARE` and inserts a
lease only while it is public; withdrawal updates the row; the final commit locks the row
`FOR UPDATE` and happens only when no lease is outstanding.

Ordering evidence: each transaction's LAST statement inserts its event after taking one
transaction-scoped advisory lock (`pg_advisory_xact_lock`), held until commit. Events are
therefore written one transaction at a time, and `seq` follows commit order among the
event-writing transactions. This is causal order from the database, not a clock.
"""
from __future__ import annotations

import subprocess
import uuid

from _sec04_pg_cluster import psql_cmd

EVENT_LOCK = 4242
_SEP = "\x1f"

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (id text PRIMARY KEY, state text NOT NULL, revision int NOT NULL);
CREATE TABLE IF NOT EXISTS leases (lease_id text PRIMARY KEY, doc_id text NOT NULL REFERENCES docs(id),
    holder text NOT NULL, trace text NOT NULL, unit int NOT NULL, state text NOT NULL);
CREATE TABLE IF NOT EXISTS workers (instance_id text PRIMARY KEY, pid int, state text NOT NULL);
CREATE TABLE IF NOT EXISTS events (seq bigserial PRIMARY KEY, kind text NOT NULL,
    trace text, doc_id text, unit int, detail text);
"""

# The event insert takes the advisory lock in its own FROM clause, so the lock is held
# before `seq` is drawn and until commit.
_EVENT = ("INSERT INTO events (kind, trace, doc_id, unit, detail) SELECT {kind}, {trace}, {doc}, "
          "{unit}, {detail} FROM (SELECT pg_advisory_xact_lock(" + str(EVENT_LOCK) + ")) AS l;")


def _ev(kind="NULL", trace="NULL", doc="NULL", unit="NULL", detail="NULL"):
    return _EVENT.format(kind=kind, trace=trace, doc=doc, unit=unit, detail=detail)


class PgStore:
    def __init__(self, host: str, port: str):
        self.conn = {"host": host, "port": str(port)}
        self.path = f"postgresql://{host}:{port}"      # for display only

    def _run(self, sql: str, **vars) -> list[str]:
        cmd = psql_cmd(self.conn) + ["-F", _SEP]
        for k, v in vars.items():
            cmd += ["-v", f"{k}={v}"]
        out = subprocess.run(cmd, input=sql, text=True, check=True, capture_output=True).stdout
        return [line for line in out.splitlines() if line != ""]

    def init(self, docs=()):
        self._run(SCHEMA)
        for d in docs:
            self._run("INSERT INTO docs VALUES (:'doc', 'public', 1);", doc=d)

    # Grants and receipts (gate side)
    def grant(self, doc_id, holder, trace, unit):
        lease_id = uuid.uuid4().hex
        out = self._run(
            "BEGIN;\n"
            "SELECT coalesce((SELECT state FROM docs WHERE id = :'doc' FOR SHARE), 'missing') AS st \\gset\n"
            "INSERT INTO leases SELECT :'lease', :'doc', :'holder', :'trace', :unit, 'outstanding' "
            "WHERE :'st' = 'public';\n"
            + _ev("CASE WHEN :'st' = 'public' THEN 'grant' ELSE 'grant_refused' END", ":'trace'", ":'doc'",
                  ":unit", "CASE WHEN :'st' = 'public' THEN :'lease' ELSE :'st' END") + "\n"
            "COMMIT;\nSELECT :'st';\n",
            doc=doc_id, holder=holder, trace=trace, unit=int(unit), lease=lease_id)
        return lease_id if out[-1] == "public" else None

    def receipt(self, lease_id, kind, holder):
        """Only the incarnation that holds the lease can write its receipt, and only while
        the lease is outstanding; a late or foreign receipt is recorded and ignored."""
        assert kind in ("acked", "ended")
        self._run(
            "BEGIN;\n"
            "WITH u AS (UPDATE leases SET state = :'kind' WHERE lease_id = :'lease' AND holder = :'holder' "
            "AND state = 'outstanding' RETURNING 1) SELECT count(*) AS n FROM u \\gset\n"
            "INSERT INTO events (kind, trace, doc_id, unit, detail) SELECT CASE WHEN :n > 0 THEN :'kind' "
            "ELSE :'kind' || '_ignored' END, x.trace, x.doc_id, x.unit, :'lease' FROM leases x, "
            f"(SELECT pg_advisory_xact_lock({EVENT_LOCK})) AS l WHERE x.lease_id = :'lease';\n"
            "COMMIT;\n",
            lease=lease_id, kind=kind, holder=holder)

    def server_accept(self, trace, unit):
        self._run("BEGIN;\n" + _ev("'server_accept'", ":'trace'", "NULL", ":unit") + "\nCOMMIT;\n",
                  trace=trace, unit=int(unit))

    def note(self, kind, trace=None, detail=None):
        self._run("BEGIN;\n" + _ev(":'kind'", ":'trace'" if trace is not None else "NULL", "NULL", "NULL",
                                   ":'detail'" if detail is not None else "NULL") + "\nCOMMIT;\n",
                  kind=kind, **({"trace": trace} if trace is not None else {}),
                  **({"detail": detail} if detail is not None else {}))

    # Withdrawal (owner side)
    def begin_withdrawal(self, doc_id):
        self._run("BEGIN;\nUPDATE docs SET state = 'withdrawing' WHERE id = :'doc' AND state = 'public';\n"
                  + _ev("'withdrawing'", "NULL", ":'doc'") + "\nCOMMIT;\n", doc=doc_id)

    def try_finalize(self, doc_id) -> str:
        """`finalized` only when this call's UPDATE moved the row from `withdrawing` to
        `private` (affected-row count from `UPDATE ... RETURNING`); `pending` while a lease
        is outstanding; `noop` otherwise (never withdrawn, or already final)."""
        out = self._run(
            "BEGIN;\n"
            "SELECT state AS st FROM docs WHERE id = :'doc' FOR UPDATE \\gset\n"
            "SELECT count(*) AS n FROM leases WHERE doc_id = :'doc' AND state = 'outstanding' \\gset\n"
            "WITH u AS (UPDATE docs SET state = 'private', revision = revision + 1 WHERE id = :'doc' "
            "AND state = 'withdrawing' AND :n = 0 RETURNING revision) "
            "SELECT count(*) AS upd FROM u \\gset\n"
            + _ev("CASE WHEN :n > 0 THEN 'finalize_pending' WHEN :upd = 1 THEN 'finalized' "
                  "ELSE 'finalize_noop' END", "NULL", ":'doc'", "NULL",
                  "CASE WHEN :n > 0 THEN :'n' WHEN :upd = 1 THEN NULL ELSE :'st' END") + "\n"
            "COMMIT;\nSELECT CASE WHEN :n > 0 THEN 'pending' WHEN :upd = 1 THEN 'finalized' "
            "ELSE 'noop' END;\n",
            doc=doc_id)
        return out[-1]

    def doc_state(self, doc_id):
        st, _, rev = self._run("SELECT state || '" + _SEP + "' || revision FROM docs WHERE id = :'doc';",
                               doc=doc_id)[-1].partition(_SEP)
        return st, int(rev)

    # Worker registry and fencing (supervisor side)
    def register_worker(self, instance_id, pid):
        self._run("INSERT INTO workers VALUES (:'inst', NULL, 'running');", inst=instance_id)

    def fence(self, instance_id):
        """Lease-specific fence for one incarnation, recorded once (see `Store.fence`)."""
        out = self._run(
            "BEGIN;\n"
            "SELECT coalesce((SELECT state FROM workers WHERE instance_id = :'inst' FOR UPDATE), 'missing') "
            "AS ws \\gset\n"
            "WITH f AS (UPDATE leases SET state = 'fenced' WHERE holder = :'inst' AND state = 'outstanding' "
            "AND :'ws' = 'running' RETURNING lease_id) "
            "SELECT coalesce(string_agg(lease_id, ',' ORDER BY lease_id), '') AS fl FROM f \\gset\n"
            "UPDATE workers SET state = 'confirmed_dead' WHERE instance_id = :'inst' AND :'ws' = 'running';\n"
            + _ev("CASE WHEN :'ws' = 'running' THEN 'fenced' ELSE 'fence_rejected' END", "NULL", "NULL",
                  "NULL", "CASE WHEN :'ws' = 'running' THEN :'inst' || ':' || :'fl' ELSE :'inst' END") + "\n"
            "COMMIT;\nSELECT :'ws' || '" + _SEP + "' || :'fl';\n",
            inst=instance_id)
        ws, _, fl = out[-1].partition(_SEP)
        if ws != "running":
            return None
        return [x for x in fl.split(",") if x]

    # Reads
    def events(self, trace=None):
        where = " WHERE trace = :'trace' OR trace IS NULL" if trace else ""
        rows = self._run("SELECT seq, kind, coalesce(trace, '\\N'), coalesce(doc_id, '\\N'), "
                         "coalesce(unit::text, '\\N'), coalesce(detail, '\\N') FROM events" + where
                         + " ORDER BY seq;", **({"trace": trace} if trace else {}))
        out = []
        for r in rows:
            seq, kind, tr, doc, unit, detail = r.split(_SEP)
            n = lambda v: None if v == "\\N" else v                      # noqa: E731
            out.append((int(seq), kind, n(tr), n(doc), None if unit == "\\N" else int(unit), n(detail)))
        return out

    def lease_states(self, trace):
        return self._run("SELECT state FROM leases WHERE trace = :'trace' ORDER BY unit;", trace=trace)

    def lease_holders(self, trace):
        return self._run("SELECT holder FROM leases WHERE trace = :'trace' ORDER BY unit;", trace=trace)

    def server_version(self):
        return self._run("SHOW server_version;")[-1]
