#!/usr/bin/env python3
"""M1 client address behind the ingress (scratch, fake data, no real Cloudflare).

Topology: clients sit on a "cf" network. 172.31.251.2 plays the Cloudflare edge (trusted by
the ingress), 172.31.251.3 is a host that reaches the ingress directly (untrusted). The
ingress is Caddy with #365's Caddyfile (trusted_proxies from INGRESS_TRUSTED_PROXIES) at
172.31.250.2; the backend trusts the edge range and the ingress address (TRUSTED_PROXY_CIDRS).

The backend's always-on login limit (gioi_han: 5 attempts per key per 600 s, key
`login:ip:<client>`) is the observable: a sixth login from the same derived client is 429,
a different client is not. Distinct e-mail addresses keep the per-identifier key out of it.

Phases (fresh backend each time, so the in-memory limit starts empty):
A correct config:
  A1 via the edge, client 198.51.100.1 behind a forged leftmost entry: 5 x 401 then 429;
  A2 via the edge, client 198.51.100.2: 401 (a different key);
  A3 direct host, a new forged X-Forwarded-For each time: 5 x 401 then 429 (forging does not
     give a fresh key), and a seventh with another forged value is still 429.
B control: backend does not trust the ingress address -> everyone shares the ingress key, so
  after client .1 used up its five, client .2 is 429.
C control: the ingress trusts nobody -> it replaces the chain with the edge's own address, so
  clients behind the edge share one key and client .2 is 429.
D control: the backend trusts the ingress but not the edge range -> the edge's address is the
  client, so clients behind the edge share one key and client .2 is 429.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


upx = _load("upx", HERE / "m1_upload_executor_rehearsal.py")
sh, docker, inspect, env_args, role_env, DB = upx.sh, upx.docker, upx.inspect, upx.env_args, upx.role_env, upx.DB

LOGINS = r"""
import http.client, json, sys
cfg = json.loads(sys.stdin.read()); out = []
for i, xff in enumerate(cfg["xff"]):
    c = http.client.HTTPConnection("172.31.251.4", 8080, timeout=10)
    h = {"Content-Type": "application/json"}
    if xff:
        h["X-Forwarded-For"] = xff
    body = json.dumps({"email": f"{cfg['tag']}-{i}@example.invalid", "password": "not-the-password"})
    try:
        c.request("POST", "/auth/login", body=body, headers=h); r = c.getresponse(); r.read()
        out.append({"status": r.status, "upstream": r.getheader("X-Upstream")})
    except Exception as e:
        out.append({"error": type(e).__name__})
    finally:
        c.close()
print(json.dumps(out))
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("--candidate-ref", "--postgres-ref", "--caddy-ref", "--caddyfile", "--app-commit", "--workdir", "--out"):
        ap.add_argument(k, required=True)
    a = ap.parse_args()
    work = Path(a.workdir).resolve(); work.mkdir(parents=False)
    run = "m1cip" + secrets.token_hex(3)
    app_net, edge_net, cf_net = f"{run}_app", f"{run}_edge", f"{run}_cf"
    caddyfile = Path(a.caddyfile).read_text()
    rep = {"record": "M1 client address behind the ingress (scratch, fake data)",
           "not_a_claim_about": ["Cloudflare", "EC2", "production"],
           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "app_commit": a.app_commit, "caddy_ref": a.caddy_ref,
           "caddyfile_sha256": __import__("hashlib").sha256(caddyfile.encode()).hexdigest()}
    started, fails, chk = [], [], {}
    data = work / "data"
    for d in ("index", "memory", "input_docs", "prestop"):
        (data / d).mkdir(parents=True)
    (work / "Caddyfile").write_text(caddyfile)
    vols = sum((["-v", f"{data / d}:/app/{d}"] for d in ("index", "memory", "input_docs")), [])

    def logins(src_ip, xffs, tag):
        p = sh(["docker", "run", "--rm", "-i", "--network", cf_net, "--ip", src_ip, "--entrypoint", "python",
                a.candidate_ref, "-I", "-c", LOGINS], input=json.dumps({"xff": xffs, "tag": tag}), check=False)
        try:
            return [x.get("status") for x in json.loads(p.stdout.strip().splitlines()[-1])]
        except Exception:
            return ["helper_failed:" + p.stderr.strip()[-120:]]

    def phase(name, trusted_backend, trusted_ingress):
        env = role_env("web", "thread", a.app_commit)
        env.pop("SKIP_MODEL_LOAD", None)
        env.update({"HF_HOME": "/hf", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "LATE_CHUNKING": "0",
                    "EMBEDDING_MODEL_NAME": "sentence-transformers/all-MiniLM-L6-v2",
                    "OLLAMA_HOST": "http://llm:11434", "READINESS_PRESTOP_DIR": "/run/prestop",
                    "TRUSTED_PROXY_CIDRS": trusted_backend,
                    "AUTH_SECRET": "m1-cip-throwaway-" + secrets.token_hex(8)})
        rep.setdefault("phases", {})[name] = {"backend_TRUSTED_PROXY_CIDRS": trusted_backend,
                                              "ingress_trusted_proxies": trusted_ingress}
        web = docker("run", "-d", "--name", f"{run}_{name}_web", "--network", app_net, "--network-alias", "backend",
                     "-v", f"{data / 'prestop'}:/run/prestop:ro", "-v", f"{hf}:/hf:ro", *vols, *env_args(env),
                     a.candidate_ref)
        started.append(web)
        docker("network", "connect", "--alias", "backend", "--ip", "172.31.250.3", edge_net, web)
        cad = docker("run", "-d", "--name", f"{run}_{name}_caddy", "--network", edge_net, "--ip", "172.31.250.2",
                     "-e", f"INGRESS_TRUSTED_PROXIES={trusted_ingress}",
                     "-v", f"{work / 'Caddyfile'}:/etc/caddy/Caddyfile:ro", a.caddy_ref)
        started.append(cad)
        docker("network", "connect", "--ip", "172.31.251.4", cf_net, cad)
        ok = False
        for _ in range(150):
            p = sh(["docker", "run", "--rm", "--network", cf_net, "--ip", "172.31.251.6", "--entrypoint", "python",
                    a.candidate_ref, "-I", "-c",
                    "import http.client;c=http.client.HTTPConnection('172.31.251.4',8080,timeout=5);"
                    "c.request('GET','/health');r=c.getresponse();r.read();print(r.status,r.getheader('X-Upstream'))"],
                   check=False).stdout.strip()
            if p == "200 backend":
                ok = True; break
            time.sleep(2)
        if not ok:
            raise RuntimeError(f"phase {name}: ingress never forwarded")
        return web, cad

    def drop(*cids):
        for c in cids:
            sh(["docker", "rm", "-f", c], check=False)

    try:
        docker("network", "create", "--internal", app_net)
        docker("network", "create", "--internal", "--subnet", "172.31.250.0/29", edge_net)
        docker("network", "create", "--internal", "--subnet", "172.31.251.0/29", cf_net)
        pg = docker("run", "-d", "--name", f"{run}_db", "--network", app_net, "--network-alias", "db",
                    "--tmpfs", "/var/lib/postgresql/data", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
                    "-e", f"POSTGRES_DB={DB}", a.postgres_ref); started.append(pg)
        for _ in range(120):
            if sh(["docker", "exec", pg, "pg_isready", "-U", "postgres", "-d", DB], check=False).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        mig = sh(["docker", "run", "--rm", "--network", app_net, "-e", "SKIP_DOTENV=1",
                  "-e", f"TEST_DATABASE_URL=postgresql://postgres@db:5432/{DB}", "--entrypoint", "python",
                  a.candidate_ref, "-m", "alembic", "upgrade", "head"], check=False)
        if mig.returncode:
            raise RuntimeError("migration failed: " + mig.stderr.strip()[-300:])
        hf = work / "hf"; hf.mkdir()
        pre = sh(["docker", "run", "--rm", "-v", f"{hf}:/hf", "-e", "HF_HOME=/hf", "--entrypoint", "python",
                  a.candidate_ref, "-c", "from sentence_transformers import SentenceTransformer as S; "
                  "S('sentence-transformers/all-MiniLM-L6-v2')"], check=False)
        rep["model_prefetch_exit"] = pre.returncode
        (work / "llm").mkdir(); (work / "llm" / "stub.py").write_text((HERE / "m1_l4_llm_stub.py").read_text())
        stub = docker("run", "-d", "--name", f"{run}_llm", "--network", app_net, "--network-alias", "llm",
                      "-v", f"{work / 'llm'}:/llm:ro", "--entrypoint", "python",
                      a.candidate_ref, "-I", "/llm/stub.py"); started.append(stub)
        edge, direct = "172.31.251.2", "172.31.251.3"
        # A: correct configuration
        web, cad = phase("a", "172.31.251.2/32,172.31.250.2/32", "172.31.251.2/32")
        a1 = logins(edge, ["203.0.113.9, 198.51.100.1"] * 6, "a1")
        a2 = logins(edge, ["198.51.100.2"], "a2")
        a3 = logins(direct, [f"203.0.113.{i}" for i in range(10, 17)], "a3")
        rep["A"] = {"edge_client_1": a1, "edge_client_2": a2, "direct_forged": a3}
        chk["A_same_client_limited_after_5"] = a1 == [401] * 5 + [429]
        chk["A_other_client_own_key"] = a2 == [401]
        chk["A_forged_xff_from_untrusted_host_does_not_escape"] = a3[:5] == [401] * 5 and a3[5:] == [429, 429]
        drop(cad, web)
        # B: backend does not trust the ingress
        web, cad = phase("b", "172.31.251.2/32", "172.31.251.2/32")
        b1 = logins(edge, ["198.51.100.1"] * 5, "b1")
        b2 = logins(edge, ["198.51.100.2"], "b2")
        rep["B"] = {"edge_client_1": b1, "edge_client_2": b2}
        chk["B_control_without_ingress_trust_clients_share_a_key"] = b1 == [401] * 5 and b2 == [429]
        drop(cad, web)
        # C: the ingress trusts nobody
        web, cad = phase("c", "172.31.251.2/32,172.31.250.2/32", "192.0.2.1/32")
        c1 = logins(edge, ["198.51.100.1"] * 5, "c1")
        c2 = logins(edge, ["198.51.100.2"], "c2")
        rep["C"] = {"edge_client_1": c1, "edge_client_2": c2}
        chk["C_control_without_edge_trust_clients_share_a_key"] = c1 == [401] * 5 and c2 == [429]
        drop(cad, web)
        # D: the backend trusts the ingress but not the edge range
        web, cad = phase("d", "172.31.250.2/32", "172.31.251.2/32")
        d1 = logins(edge, ["198.51.100.1"] * 5, "d1")
        d2 = logins(edge, ["198.51.100.2"], "d2")
        rep["D"] = {"edge_client_1": d1, "edge_client_2": d2}
        chk["D_control_backend_without_edge_trust_clients_share_a_key"] = d1 == [401] * 5 and d2 == [429]
        drop(cad, web)
    except Exception as exc:
        rep["stopped"] = f"{type(exc).__name__}: {exc}"[:400]
        fails.append("stopped")
    finally:
        for c in started:
            sh(["docker", "rm", "-f", c], check=False)
        for n in (cf_net, edge_net, app_net):
            sh(["docker", "network", "rm", n], check=False)
    rep["checks"] = chk
    fails += [k for k, v in chk.items() if not v]
    rep["failures"] = fails
    rep["verdict"] = "pass" if not fails else "fail"
    Path(a.out).write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(json.dumps({"verdict": rep["verdict"], "failures": fails}, indent=1))


if __name__ == "__main__":
    main()
