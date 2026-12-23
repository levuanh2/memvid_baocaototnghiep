"""Replay the archived guard-mutation receipts (scratch audit, independent of the bash classifier).
argv: <repo root> <dir with downloaded logs>"""
import re, sys, pathlib
root, logs = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
drv = (root / "scripts/tests/test_deploy_guard_mutations.sh").read_text()
be = re.findall(r"^run_mutation ([\w-]+)", drv, re.M)
fe = ["fe-" + n for n in re.findall(r"^run_fe_mutation ([\w-]+)", drv, re.M)]
rows = {}
for line in (root / "scripts/tests/guard_mutation_expected.tsv").read_text().splitlines():
    if line.startswith("#") or not line.strip():
        continue
    n, k, a = line.split("\t", 2)
    assert n not in rows, f"duplicate row {n}"
    rows[n] = (int(k), a)
files = sorted(p.name for p in logs.iterdir())
assert all(f.endswith(".log") for f in files), files
names = [f[:-4] for f in files]
controls = sorted(n for n in names if n.startswith("control-"))
assert set(names) - set(controls) == set(be) | set(fe), "mutant receipts differ from the driver"
assert set(rows) == set(be) | set(fe) and len(be) == 68 and len(fe) == 7, "table differs from the driver"
assert len(names) == len(set(names)) == 82 and len(controls) == 7, (len(names), len(controls))
def read(n): return (logs / f"{n}.log").read_text(errors="replace").splitlines()
def passes(n): return [l for l in read(n) if l.startswith("PASS: ")]
def norm(s):
    s = re.sub(r"(/[^\s\"']*)?/tmp\.[A-Za-z0-9]+", "<tmp>", s)
    return re.sub(r"\b[0-9a-f]{40}\b", "<sha>", s).rstrip()
ref = {}
for c in controls:
    last = read(c)[-1]
    sec = {"All deploy pinning scenarios passed.": "be", "deploy_frontend: all scenarios passed": "fe"}[last]
    assert ref.setdefault(sec, passes(c)) == passes(c), f"control {c} passed other scenarios"
counts = {s: sum(1 for c in controls if read(c)[-1].startswith("All" if s == "be" else "deploy_frontend")) for s in ("be", "fe")}
assert counts == {"be": 5, "fe": 2}, counts
bad = 0
for n in be + fe:
    k, want = rows[n]
    p = passes(n); r = ref["fe" if n.startswith("fe-") else "be"]
    first = next((l[6:] for l in read(n) if l.startswith("FAIL: ")), None)
    ok = first is not None and p == r[:k] and len(p) == k and norm(first) == want
    bad += not ok
    print(("OK  " if ok else "BAD ") + f"{n}: scenario {k + 1} ({r[k][6:70] if k < len(r) else 'END'})")
print(f"replayed {len(be) + len(fe) - bad}/75 mutant receipts, 7 controls ({counts}), 82 unique files")
sys.exit(1 if bad else 0)
