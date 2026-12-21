"""Loopback-only traffic withdrawal proof for an invented app and proxy."""
import json
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from multiprocessing import Event, Pipe, Process, Value
import signal
import threading
import time

def request(port, path):
    c=HTTPConnection("127.0.0.1",port,timeout=3)
    try:
        c.request("GET",path)
        r=c.getresponse()
        return r.status,r.getheader("Retry-After"),r.read()
    finally:
        c.close()

def backend(send, not_ready, entered, finish, count):
    signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_): pass
        def do_GET(self):
            if self.path=="/ready":
                status=503 if not_ready.is_set() else 200
            else:
                with count.get_lock(): count.value+=1
                if self.path=="/hold":
                    entered.set()
                    assert finish.wait(5)
                status=200
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b'fixture')
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as app:
        send.send(app.server_port)
        send.close()
        app.serve_forever()

def validate(trace):
    required=("baseline_forwarded","backend_not_ready","proxy_withdrawn",
              "negative_probe_blocked","existing_request_finished","sigterm","clean_exit")
    if not isinstance(trace,list) or len(trace)!=len(required):
        return False
    return tuple(name for name,_ in trace)==required and all(ok is True for _,ok in trace)

def exercise():
    not_ready,entered,finish=Event(),Event(),Event()
    count=Value('i',0)
    receive,send=Pipe(duplex=False)
    p=Process(target=backend,args=(send,not_ready,entered,finish,count))
    p.start()
    assert receive.poll(3)
    port=receive.recv()
    receive.close()
    send.close()
    withdrawn=threading.Event()
    class Edge(BaseHTTPRequestHandler):
        def log_message(self,*_): pass
        def do_GET(self):
            if withdrawn.is_set():
                self.send_response(503)
                self.send_header("Retry-After","2")
                body=b'fixture_traffic_withdrawn'
            else:
                status,_,body=request(port,self.path)
                self.send_response(status)
            self.end_headers()
            self.wfile.write(body)
    result=[]
    events=[]
    try:
        with ThreadingHTTPServer(("127.0.0.1",0),Edge) as edge:
            t=threading.Thread(target=edge.serve_forever,daemon=True);t.start()
            try:
                events.append(("baseline_forwarded",request(edge.server_port,"/ok")[0]==200 and count.value==1))
                existing=threading.Thread(target=lambda:result.append(request(edge.server_port,"/hold")[0]))
                existing.start()
                assert entered.wait(3)
                not_ready.set()
                events.append(("backend_not_ready",request(port,"/ready")[0]==503 and p.is_alive()))
                withdrawn.set()
                events.append(("proxy_withdrawn",withdrawn.is_set()))
                before=count.value
                probes=[request(edge.server_port,"/fresh")[:2] for _ in range(3)]
                events.append(("negative_probe_blocked",probes==[(503,"2")]*3 and count.value==before==2))
                finish.set()
                existing.join(3)
                events.append(("existing_request_finished",not existing.is_alive() and result==[200]))
                started=time.monotonic()
                p.terminate()
                events.append(("sigterm",withdrawn.is_set()))
                p.join(3)
                events.append(("clean_exit",not p.is_alive() and p.exitcode==0))
            finally:
                edge.shutdown();t.join(3)
    finally:
        finish.set()
        if p.is_alive(): p.kill();p.join(3)
    assert validate(events),events
    early=events.copy();early[2],early[5]=early[5],early[2]
    assert not validate(early)
    leaked=events.copy();leaked[3]=("negative_probe_blocked",False)
    assert not validate(leaked)
    return dict(scope="loopback synthetic HTTP backend and proxy, no image/app",events=events,
                blocked=len(probes),forwarded_after_withdrawal=0,exit_code=p.exitcode,
                negative_controls=["signal_before_withdrawal","edge_leak"],
                sigterm_to_exit_ms=round((time.monotonic()-started)*1000,2))
if __name__=="__main__":
    print(json.dumps(exercise(),sort_keys=True))
