import os,sys,sqlite3,time,resource,json,tempfile,subprocess
from pathlib import Path
from statistics import median
from time import perf_counter as now
HERE=Path(__file__).resolve().parent
BE=HERE.parent/'rev362'/'BE'

def disk(root):
    logical=allocated=journal=0
    for p in root.rglob('*'):
        try:
            if not p.is_file(): continue
            s=p.stat()
        except FileNotFoundError: continue
        logical+=s.st_size
        allocated+=s.st_blocks*512
        if p.name.endswith('-journal'):journal+=s.st_size
    return (logical,allocated,journal)

def rss():
    return int(next(x for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('VmRSS:')).split()[1])*1024

def peak():
    return int(next(x for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('VmHWM:')).split()[1])*1024

import fcntl, hashlib,contextlib
sys.path[:0]=[str(HERE),str(BE)]
def audit(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.sendto','socket.bind'):
        raise RuntimeError("network disabled")
sys.addaudithook(audit)
from app.domains.vectorstore import generation_catalog as gc
import layout
def stage(root,n,rev):
    out=dict(base=rss(),mode='stage',n=n,rev=rev)
    from scripts import stage_generation as op
    from langchain_core.embeddings import Embeddings
    from app.domains.vectorstore import store,allowlist
    from app.clients import llm_factory
    import numpy as np
    class Local(Embeddings):
        def embed_query(self,text):raise AssertionError
        def embed_documents(self,texts):
            a=np.zeros((len(texts),1024),dtype=np.float32)
            for i,t in enumerate(texts):a[i,int(t[:8])%1024]=1
            return list(a)
    emb=Local()
    llm_factory.get_embeddings=lambda:emb
    llm_factory.embedding_identity=store.embedding_identity=lambda:dict(
        embedding_provider="local",embedding_model_name="synthetic",embedding_strategy="encode")
    docs=n//64
    allowlist.tai=lambda:{str(i):dict(classification=allowlist.CONFIRMED_PRODUCTION,
                                     eligible_for_index=True) for i in range(docs)}
    out.update(base=rss(),base_peak=peak(),docs=docs)
    if rev==1:
        parent=gc.initialize(root)
        layout.init(root.parent/"files",parent)
    else:
        t=now()
        parent=gc.head(root)
        out['head_ms']=(now()-t)*1000
    rows=[dict(document_id=str(i//64),source_stem=f"doc_{i//64:04}",chunk_id=str(i),
               ingest_origin="production",text=(f"{i:08} rev{rev} "+("synthetic sample "*64))[:1024])
          for i in range(n)]
    t=now()
    original=op.persistence.doc_artifact
    def observe(path):
        out['stage_disk']=disk(path)
        return original(path)
    op.persistence.doc_artifact=observe
    staged=op.stage(root,expected=parent,revision=rev,rows=rows)
    out.update(stage_ms=(now()-t)*1000,stage_peak=peak(),pre_publish=rss(),
               files={k:len(v) for k,v in staged.bundle.files().items()})
    return out,staged
SEALS=15  # Linux fcntl.h, immutable memfd
def pack(staged):
    fd=os.memfd_create('validated',os.MFD_ALLOW_SEALING)
    parts=staged.bundle.files()
    with os.fdopen(fd,'wb',closefd=False) as f:
        f.write(json.dumps([staged.parent,staged.bundle.generation,staged.bundle.revision,
                            staged.count,staged.descriptor,list(map(len,parts.values()))]).encode()+b'\n')
        for data in parts.values():f.write(data)
    fcntl.fcntl(fd,1033,SEALS)
    return fd

def unpack(fd):
    assert fcntl.fcntl(fd,1034)&SEALS==SEALS
    with os.fdopen(fd,'rb') as f:
        f.seek(0)
        p,g,r,count,raw,sizes=json.loads(f.readline())
        b=gc.Bundle(g,r,*(f.read(size) for size in sizes))
        assert not f.read(1)
    s=gc.Staged(p,b,count,raw)
    assert s.binding()==raw
    return s

def write(root,out,fd):
    from app.domains.vectorstore import store
    out.update(base=rss())
    staged=unpack(fd)
    out.update(loaded=rss())
    # Observe the actual sqlite3 context transaction without changing any SQL.
    connect=sqlite3.connect
    class Observed(sqlite3.Connection):
        start=None
        def execute(self,sql,*args,**kwargs):
            result=super().execute(sql,*args,**kwargs)
            if sql=='BEGIN IMMEDIATE': self.start=now()
            return result
        def __exit__(self,*args):
            if self.start:
                tick=now()
                out['precommit_disk']=disk(root)
                out['scan_ms']=(now()-tick)*1000
                before=now()
            result=super().__exit__(*args)
            if self.start:
                end=now()
                out.update(lock_ms=(end-self.start)*1000,commit_ms=(end-before)*1000)
            return result
    sqlite3.connect=lambda *a,**kw:connect(*a,factory=Observed,**kw)
    t=now()
    fn=gc.publish if root.name=='blob' else layout.publish
    generation=fn(root,staged)
    out.update(ms=(now()-t)*1000,peak=peak(),end_disk=disk(root))
    assert generation==staged.bundle.generation and out['lock_ms']>0
    return staged.bundle.descriptor()

def read(root,out,mode):
    out['base']=rss()
    times=[]
    for _ in range(5):
        t=now()
        if root.name=='blob':
            b=gc.read(root)
        else:
            with layout.pin(root) as h:
                if mode=='load': b=layout.load(h)
                if mode=='verify':layout.verify(h)
        times.append((now()-t)*1000)
        if mode=='load':
            assert b.revision==out['rev']
            if len(times)==1:desc=b.descriptor()
            del b
        else:desc=h[2]
    out.update(ms=times,peak=peak())
    return desc

def worker():
    mode,kind,size,rev,fd=sys.argv[1:]
    root=Path.cwd()/kind
    out=dict(mode=mode,kind=kind,n=int(size),rev=int(rev))
    desc=write(root,out,int(fd)) if mode=='write' else read(root,out,mode)
    out['digest']=hashlib.sha256(desc.encode()).hexdigest()
    print(json.dumps(out))

def monitored(cmd,cwd,env,roots,fd=None):
    before=[disk(r) for r in roots]
    peakdisk=before[:]
    p=subprocess.Popen(cmd,env=env,cwd=cwd,pass_fds=() if fd is None else (fd,),
                       text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    while p.poll() is None:
        for i,root in enumerate(roots):
            try:peakdisk[i]=tuple(map(max,peakdisk[i],disk(root)))
            except FileNotFoundError:pass
        time.sleep(.002)
    stdout,err=p.communicate()
    if p.returncode:raise RuntimeError((stdout,err))
    out=json.loads(stdout.splitlines()[-1])
    if len(roots)==1:
        out.update(start_disk=before[0],peak_disk=list(map(max,peakdisk[0],disk(roots[0]),
                    out.get('precommit_disk',(0,0,0)))))

    if len(roots)>1:print(json.dumps(out),flush=True)
    return out

def main():
    for n in (1024,8192):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            d=Path(tmp)
            env=dict(PATH=os.environ['PATH'],HOME=tmp,DATA_DIR=tmp,INDEX_DIR=str(d/'unused-index'),
                SKIP_MODEL_LOAD='1',MEMVID_DISABLE_LC_DEFAULTS='1',HF_HUB_OFFLINE='1',
                TRANSFORMERS_OFFLINE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
                MKL_NUM_THREADS='1',TMPDIR=tmp)
            prefix=[sys.executable,'-I','-B',str(HERE/'compare.py')]
            for rev in range(1,5):
                monitored(prefix+['build',str(n),str(rev)],d,env,[d/'blob',d/'files'])

def build(n,rev):
    d=Path.cwd()
    out,s=stage(d/'blob',n,rev)
    digest=hashlib.sha256(s.bundle.descriptor().encode()).hexdigest()
    out.update(digest=digest)
    fd=pack(s)
    # Child processes write JSON lines to the parent log, not application data.
    kids=[]
    for kind in (('blob','files') if rev%2 else ('files','blob')):
        for mode in (['write'] if rev==1 else ['write','load']+(['pin','verify'] if kind=='files' else [])):
            args=[sys.executable,'-I','-B',str(HERE/'compare.py'),mode,kind,str(n),str(rev),str(fd)]
            result=monitored(args,d,os.environ,[d/kind],fd if mode=='write' else None)
            assert result['digest']==digest
            kids.append(result)
    os.close(fd)
    print(json.dumps(dict(out=out,kids=kids)))

if __name__=='__main__':
    if len(sys.argv)==1:main()
    elif sys.argv[1]=='build':build(int(sys.argv[2]),int(sys.argv[3]))
    else:worker()

