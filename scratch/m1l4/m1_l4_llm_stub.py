"""Isolated test LLM for L-M1-5a's success case: an Ollama-compatible HTTP stub.

Not a model. Answers POST /api/chat and /api/generate with a fixed short Vietnamese
summary after a fixed delay, so an accepted ingest is observably mid-flight; GET returns
an empty model list. /__stub/stats reports how many calls it answered. Runs from the
candidate image's Python on the internal network only.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import os
DELAY = float(os.environ.get("STUB_DELAY", "1.0"))
S = {"calls": 0, "first_call_at": None, "log": []}
L = threading.Lock()
TEXT = "Tóm tắt thử nghiệm của tài liệu tổng hợp."


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/__stub/stats":
            with L:
                return self._send(dict(S))
        return self._send({"models": []})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            req = {}
        msgs = req.get("messages") or [{"content": req.get("prompt", "")}]
        head = str((msgs[-1] or {}).get("content", ""))[:100]
        with L:
            S["calls"] += 1
            S["first_call_at"] = S["first_call_at"] or time.time()
            S["log"].append({"t": time.time(), "path": self.path, "model": req.get("model"),
                             "prompt_head": head})
        time.sleep(DELAY)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        base = {"model": req.get("model", "stub"), "created_at": now, "done": True, "done_reason": "stop",
                "total_duration": 1, "load_duration": 1, "prompt_eval_count": 1, "prompt_eval_duration": 1,
                "eval_count": 1, "eval_duration": 1}
        if self.path.startswith("/api/chat"):
            return self._send(dict(base, message={"role": "assistant", "content": TEXT}))
        if self.path.startswith("/api/generate"):
            return self._send(dict(base, response=TEXT))
        return self._send({"error": "not supported"}, 404)


ThreadingHTTPServer(("0.0.0.0", 11434), H).serve_forever()
