"""Single-document, single-process specification. No runtime imports."""
from dataclasses import dataclass, replace
from threading import Lock
from uuid import uuid4

class Refused(Exception): pass

def require(condition):
    if not condition:
        raise Refused("attempt unavailable")

def fresh():
    return uuid4().hex

@dataclass(frozen=True)
class Authority:
    owner:str
    scope:str
    epoch:int
    lineage:str
    revision:int
    allowed:bool=True

    def check(self):
        require(self.allowed is True)
        for x in (self.owner,self.scope,self.lineage):
            require(type(x) is str and bool(x.strip()))
        for x in (self.epoch,self.revision):
            require(type(x) is int and 0<=x<2**63-1)

@dataclass(frozen=True)
class Binding:
    job:str
    doc:str
    incarnation:str
    auth:Authority

@dataclass(frozen=True)
class Record:
    live:Binding
    captured:Binding
    key:str
    status:str="pending"
    phase:str="BLOCKED"
    rows:tuple=()

class Coordinator:
    def __init__(self):
        self.lock=Lock()
        self.record=None

    def create(self,authenticated,authority):
        # Internal authenticated principal + trusted live authority, never queue data.
        with self.lock:
            require(self.record is None and type(authority) is Authority)
            authority.check()
            require(type(authenticated) is str and authenticated==authority.owner)
            doc=fresh()
            auth=replace(authority,revision=authority.revision+1)
            auth.check()
            b=Binding(doc,doc,fresh(),auth)
            self.record=Record(b,b,fresh())
            return self.record.key

    def _verify(self,key):
        r=self.record
        require(r is not None and type(key) is str and bool(key) and key==r.key)
        require(r.status=="pending" and r.phase=="BLOCKED")
        for b in (r.live,r.captured):
            require(type(b) is Binding and type(b.auth) is Authority)
            b.auth.check()
            require(all(type(x) is str and x.strip() for x in (b.job,b.doc,b.incarnation)))
        require(r.live==r.captured)
        return r

    def reissue(self,key):
        with self.lock:
            r=self._verify(key)
            self.record=replace(r,key=fresh())
            return self.record.key

    def worker(self,key,graph,stage,between=lambda:None):
        with self.lock:
            self._verify(key)
        between()  # deterministic invalidation boundary before any writes
        with self.lock:
            r=self._verify(key)
            b=r.captured
            state=dict(job_id=b.job,source_id=b.doc,current_node="EmbedAndIndex",error=None)
            ok=graph.persist(state,["synthetic"],["H"],[1],graph.timer)
            if ok is not True or not stage.complete(b.doc):
                # Discard the private stage, including any fallback count write.
                state["error"]="document persistence failed"
                require(graph.route(state)=="ErrorHandler")
                self.record=replace(r,status="error")
                return graph.error(state)
            require(graph.route(state)=="Continue")
            auth=replace(b.auth,revision=b.auth.revision+1)
            auth.check()
            self.record=replace(r,status="persisted",live=replace(b,auth=auth),
                                rows=stage.rows)
            return state
