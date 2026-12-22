"""Scratch only. Private directories created by compare.py. No external artifacts."""
from contextlib import closing, contextmanager, ExitStack
from pathlib import Path
import os, sqlite3, re, json, stat, hashlib
from app.domains.vectorstore import generation_catalog as gc

NAMES=("index.faiss","index.pkl","index.json")

def need(value):
    if not value: raise gc.PublicationError("invalid snapshot")

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

def connect(root,create=False):
    db=sqlite3.connect((root/"descriptor.sqlite").as_uri()+("?mode=rwc" if create else "?mode=rw"),
                       uri=True,isolation_level=None)
    db.execute("PRAGMA synchronous=FULL")
    need(db.execute("PRAGMA journal_mode").fetchone()==("delete",))
    return db

def init(root,parent):
    root.mkdir(mode=0o700)
    with closing(connect(root,True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE current(slot INTEGER PRIMARY KEY CHECK(slot=1), gen TEXT, rev INTEGER, descriptor TEXT)")
        db.execute("INSERT INTO current VALUES(1,?,0,NULL)",(parent,))
    sync_dir(root)
    sync_dir(root.parent)

def head(db):
    row=db.execute("SELECT gen,rev,descriptor FROM current WHERE slot=1").fetchone()
    need(row and re.fullmatch("[a-f0-9]{32}",row[0]) and type(row[1]) is int)
    g,r,raw=row
    if r==0:
        need(raw is None)
        return row
    d=json.loads(raw)
    need(r>0 and d["generation"]==g and d["revision"]==r and d["schema"]==1)
    need(set(d["files"])==set(NAMES))
    for size,digest in d["files"].values():
        need(type(size) is int and size>0 and re.fullmatch("[a-f0-9]{64}",digest))
    return row

@contextmanager
def handles(root,g,r,raw):
    need(r>0 and re.fullmatch("[a-f0-9]{32}",g))
    d=json.loads(raw)
    with ExitStack() as stack:
        directory=os.open(root/g,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        stack.callback(os.close,directory)
        need(set(os.listdir(directory))==set(NAMES))
        fds=[]
        for name in NAMES:
            fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=directory)
            stack.callback(os.close,fd)
            s=os.fstat(fd)
            need(stat.S_ISREG(s.st_mode) and s.st_size==d["files"][name][0] and
                 s.st_nlink==1 and not s.st_mode & 0o222)
            fds.append(fd)
        yield (g,r,raw,tuple(fds))

def pin(root):
    with closing(connect(root)) as db:
        key=head(db)
    return handles(root,*key)

def verify(h):
    # Read only via already opened handles, checking every byte before use.
    _,_,raw,fds=h
    for name,fd in zip(NAMES,fds):
        sha=hashlib.sha256()
        pos=0
        while data:=os.pread(fd,262144,pos):
            sha.update(data)
            pos+=len(data)
        need([pos,sha.hexdigest()]==json.loads(raw)["files"][name])

def load(h):
    g,r,raw,fds=h
    b=gc.Bundle(g,r,*(os.pread(fd,os.fstat(fd).st_size,0) for fd in fds))
    need(b.descriptor()==raw)
    return b

def publish(root,staged,after_sync=lambda:None):
    b=staged.bundle
    need(staged.count>0 and staged.binding()==staged.descriptor)
    need(re.fullmatch("[a-f0-9]{32}",b.generation) and type(b.revision) is int and b.revision>0)
    with closing(connect(root)) as db:
        old=head(db)
    if old[0]!=staged.parent or old[1]>=b.revision: raise gc.Conflict("stale")
    meta=json.loads(b.metadata)
    info=meta["__meta__"]
    need(info["version"]=="1.2" and info["vector_backend"]=="langchain_faiss"
         and info["rebuilt_from"]=="postgres.document_chunks"
         and info["embedding_provider"]=="local" and info["num_chunks"]==staged.count
         and len(meta)==staged.count+1 and all(isinstance(meta[str(i)][k],str)
         and meta[str(i)][k].strip() for i in range(staged.count) for k in ("text","source_stem")))
    raw=b.descriptor()
    directory=root/b.generation
    directory.mkdir(mode=0o700)  # exclusive unique name, invisible to descriptor readers
    for name,data in b.files().items():
        with (directory/name).open("xb") as f:
            need(f.write(data)==len(data))
            f.flush()
            os.fchmod(f.fileno(),0o400)
            os.fsync(f.fileno())
    sync_dir(directory)
    sync_dir(root)
    new=(b.generation,b.revision,raw)
    with handles(root,*new) as h: verify(h)
    after_sync()
    with closing(connect(root)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if head(db)!=old: raise gc.Conflict("lost CAS")
        db.execute("UPDATE current SET gen=?,rev=?,descriptor=? WHERE slot=1",new)
        need(head(db)==new)
    return b.generation

