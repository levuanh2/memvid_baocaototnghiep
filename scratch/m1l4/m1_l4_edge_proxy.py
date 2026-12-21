"""Scratch ingress for L-M1-5a: forwards to backend:8080 only while it is admitted.

Starts closed and opens once backend /ready answers 200. Polls /ready every 0.25 s;
the first non-200 withdraws it, and it stays withdrawn (a later ready instance does not
reopen it). While closed or withdrawn every client request, on a new or reused
connection, gets 503 with Retry-After and is not forwarded. Each forward opens its own
upstream connection. /__edge/stats reports counts and timestamps; it is never forwarded.
"""
import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

S = {"state": "closed", "opened_at": None, "withdrawn_at": None, "forwarded": 0, "refused": 0,
     "forward_times": [], "last_ready": None, "polls": 0}
L = threading.Lock()


def poll():
    while True:
        try:
            c = http.client.HTTPConnection("backend", 8080, timeout=2)
            c.request("GET", "/ready")
            r = c.getresponse(); r.read(); st = r.status; c.close()
        except Exception:
            st = None
        with L:
            S["polls"] += 1; S["last_ready"] = st
            if S["state"] == "closed" and st == 200:
                S["state"], S["opened_at"] = "open", time.time()
            elif S["state"] == "open" and st != 200:
                S["state"], S["withdrawn_at"] = "withdrawn", time.time()
        time.sleep(0.25)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _go(self):
        if self.path == "/__edge/stats":
            with L:
                b = json.dumps(S).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers()
            self.wfile.write(b); return
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        with L:
            ok = S["state"] == "open"
            if ok:
                S["forwarded"] += 1; S["forward_times"].append(time.time())
            else:
                S["refused"] += 1
        if not ok:
            b = b'{"error":"edge_withdrawn"}'
            self.send_response(503); self.send_header("Retry-After", "5")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        hdr = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection", "content-length")}
        try:
            c = http.client.HTTPConnection("backend", 8080, timeout=60)
            c.request(self.command, self.path, body=body, headers=hdr)
            r = c.getresponse(); data = r.read()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            c.close()
        except Exception:
            b = b'{"error":"upstream_failed"}'
            self.send_response(502); self.send_header("Content-Length", str(len(b))); self.end_headers()
            self.wfile.write(b)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _go


threading.Thread(target=poll, daemon=True).start()
ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
