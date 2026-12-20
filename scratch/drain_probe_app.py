import time, uuid
from flask import request
from app import lifecycle
from app.main import app
from app.domains.jobs import jobs_store

@app.get("/__drain_probe/start")
def _start():
    jid = "probe-" + uuid.uuid4().hex[:8]
    secs = float(request.args.get("secs", "3"))
    jobs_store.create_job(jid, "query", status="running")
    def work():
        time.sleep(secs)
        jobs_store.update_job(jid, status="done")
    lifecycle.start_background(work, name="probe-job", job_id=jid)
    return jid
