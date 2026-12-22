import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
engine=run.create_engine("sqlite://")
with engine.connect() as c:
    c.exec_driver_sql("PRAGMA foreign_keys=ON")
result=run.receipt()
run.cases(engine,result,False)
run.require(result["checks"]=={c:"NOT RUN" if c=="contention" else "PASS" for c in run.CASES},"coverage")
print("SQLite sequential only",result["checks"])
engine.dispose()
import inspect,textwrap,hashlib,json
scope=textwrap.dedent(inspect.getsource(run.scope_for(engine)))
run.require(hashlib.sha256(scope.encode()).hexdigest()=="ff9d97a7bd7b52dbd165afa124bc11f44dbe203a37b7c1d814d443ae178f47db","session helper drift")
lab=run.Lab(Path("/nonexistent"),None,run.receipt())
with lab.private():
    run.require(lab.root.is_dir(),"scratch creation")
run.require(not lab.root.exists(),"scratch retained")
print("Pinned session scope and empty private cleanup PASS")
