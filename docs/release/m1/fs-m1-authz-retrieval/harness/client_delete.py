"""Case 8: owner deletes D1, then searches again. Reads tokens from the private file and deletes it."""
import json, os, sys, urllib.request, urllib.error
BASE = "http://127.0.0.1:8080"
p = json.load(open(sys.argv[1])); os.remove(sys.argv[1])
def call(method, path, body=None):
    h = {"Authorization": "Bearer " + p["ta"]}; data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode())
        except Exception: return e.code, None
out = {}
out["delete_http"] = call("DELETE", f"/api/documents/{p['d1']}")[0]
c, js = call("POST", "/api/search", {"query": p["qa"], "top_k": 10})
out["global_after_delete"] = {"http": c, "doc_ids": [r.get("document_id") for r in (js or {}).get("results") or []]}
c, js = call("POST", f"/api/documents/{p['d1']}/search", {"query": p["qa"], "top_k": 5})
out["doc_after_delete"] = {"http": c, "n": len((js or {}).get("results") or [])}
json.dump(out, open(sys.argv[2], "w"), indent=1)
