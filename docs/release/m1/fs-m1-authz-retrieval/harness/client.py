"""Synthetic authorized-retrieval client. Talks to 127.0.0.1:8080 inside the isolated netns.
Invented users and invented texts only."""
import json, sys, time, secrets, urllib.request, urllib.error
BASE = "http://127.0.0.1:8080"
cfg = json.load(open(sys.argv[1]))
out = {"calls": []}

def call(method, path, token=None, body=None, files=None, who=""):
    headers, data = {}, None
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        data = json.dumps(body).encode(); headers["Content-Type"] = "application/json"
    if files is not None:
        b = "----m1ret" + secrets.token_hex(6)
        name, content = files
        data = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: text/plain\r\n\r\n").encode() + content.encode() + f"\r\n--{b}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={b}"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            code, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        code, text = e.code, e.read().decode()
    try:
        js = json.loads(text)
    except Exception:
        js = None
    out["calls"].append({"method": method, "path": path, "as": who, "status": code})
    return code, js

def upload_and_wait(tok, who, fname, text):
    c, js = call("POST", "/api/documents/upload", token=tok, files=(fname, text), who=who)
    sid = (js or {}).get("document_id") or (js or {}).get("source_id") or (js or {}).get("id")
    rec = {"upload_http": c, "document_id": sid, "upload_error": (js or {}).get("error") if c >= 400 else None}
    trace, st, deadline = [], None, time.time() + cfg["timeout"]
    while sid and time.time() < deadline:
        c, st = call("GET", f"/sources/{sid}/status", token=tok, who=who)
        s = (st or {}).get("status")
        if not trace or trace[-1] != s:
            trace.append(s)
        if s in ("ready", "index_ready", "error"):
            break
        time.sleep(1)
    rec["status_trace"] = trace
    rec["status_final"] = {k: (st or {}).get(k) for k in ("status", "error", "chunk_query", "stage")} if st else None
    c, job = call("GET", f"/api/jobs/{sid}", token=tok, who=who)
    rec["job"] = {k: (job or {}).get(k) for k in ("status", "error", "current_node")}
    c, doc = call("GET", f"/api/documents/{sid}", token=tok, who=who)
    rec["document"] = {"http": c, "status": (doc or {}).get("status"), "source_stem": (doc or {}).get("source_stem")}
    return rec

def hits(js):
    return [{"document_id": r.get("document_id"), "chunk_id": r.get("chunk_id"),
             "chunk_index": r.get("chunk_index"), "has_text": bool(r.get("text"))}
            for r in ((js or {}).get("results") or [])]

c1, ja = call("POST", "/auth/register", body={"email": cfg["email_a"], "password": cfg["pw"]}, who="u1")
c2, jb = call("POST", "/auth/register", body={"email": cfg["email_b"], "password": cfg["pw"]}, who="u2")
ta, tb = (ja or {}).get("token"), (jb or {}).get("token")
out["register"] = [c1, c2]
out["tokens_distinct"] = bool(ta and tb and ta != tb)
out["d1"] = upload_and_wait(ta, "u1", cfg["d1_name"], cfg["d1_text"])
out["d2"] = upload_and_wait(tb, "u2", cfg["d2_name"], cfg["d2_text"])
d1, d2 = out["d1"]["document_id"], out["d2"]["document_id"]
qa, qb = cfg["phrase_a"], cfg["phrase_b"]
cases = {}
c, js = call("POST", f"/api/documents/{d1}/search", token=ta, body={"query": qa, "top_k": 5}, who="u1")
cases["c1_owner_doc_search"] = {"http": c, "hits": hits(js)}
c, js = call("POST", "/api/search", token=ta, body={"query": qa, "top_k": 10}, who="u1")
cases["c2_owner_global_search"] = {"http": c, "hits": hits(js)}
c, js = call("POST", "/api/search", token=ta, body={"query": qb, "top_k": 10}, who="u1")
cases["c3_owner_searches_other_phrase"] = {"http": c, "hits": hits(js)}
c, js = call("POST", "/api/search", token=tb, body={"query": qb, "top_k": 10}, who="u2")
cases["c3b_other_owner_global_search"] = {"http": c, "hits": hits(js)}
c, js = call("POST", f"/api/documents/{d2}/search", token=ta, body={"query": qb, "top_k": 5}, who="u1")
cases["c4_other_users_doc"] = {"http": c, "hits": hits(js)}
cases["c5_anonymous"] = {
    "doc_search": call("POST", f"/api/documents/{d1}/search", body={"query": qa}, who="anon")[0],
    "global_search": call("POST", "/api/search", body={"query": qa}, who="anon")[0]}
bad = "Bearer-invalid-" + secrets.token_hex(8)
cases["c5b_invalid_token"] = {
    "doc_search": call("POST", f"/api/documents/{d1}/search", token=bad, body={"query": qa}, who="badtoken")[0],
    "global_search": call("POST", "/api/search", token=bad, body={"query": qa}, who="badtoken")[0]}
out["cases"] = cases
out["tokens_for_verify"] = None  # tokens are never written out
json.dump(out, open(sys.argv[2], "w"), indent=1)
# hand tokens to the delete phase through a private file removed afterwards
json.dump({"ta": ta, "d1": d1, "qa": qa}, open(sys.argv[3], "w"))
