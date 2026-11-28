"""Every case, REPS runs each, under each variant named: k1-steps, k1-programs, k2-steps, k2-programs.

k is 72's act bound: at k=1 a frame holding ls and cat delegates, at k=2 it acts. steps is 72's
engine; programs adds agentic programs. Each run gets its own copy of the test directories, and is
scored from its event log alone. Usage:
OUT=data/<round> [CASES=a,b] [WORKERS=2] [PROVIDER=codex MODEL=...] python3 -I bench.py REPS VARIANT ...
"""
import concurrent.futures, glob, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "testdir")
OUT = os.path.join(HERE, os.environ.get("OUT", "data/1-first"))
EXPECT = {"cat-a": ["hello from notes"], "cat-b": ["skyra"], "scatter": ["meeting at nine"],
          "scatter-rev": ["meeting at ten"], "count-cat": ["2"], "find-eggs": ["list-6.txt"],
          "cat-all": [f"{w} pie" for w in ("apple", "cherry", "banana", "plum", "fig")],
          "nested": ["first folder", "second folder"],
          "find-eggs-40": ["list-37.txt"], "all-eggs": ["list-1.txt", "list-3.txt", "list-6.txt"],
          "unreadable": ["oak tree", "pine tree", "elm tree", "ash tree"], "deep": ["deep inside"],
          "hidden": ["hidden note"], "spaces": ["spaced out"]}  # each must be in an answer
EXCLUDE = {"all-eggs": [f"list-{i}.txt" for i in (2, 4, 5, 7, 8)]}  # and none of these
GIVEUP = {"missing", "ambiguous", "words-cat", "sum-cat", "eggs-twice"}  # these should end failed
VARIANT = re.compile(r"^k([1-9])-(steps|programs)$")


def one(variant, case, rep):
    k, mode = VARIANT.match(variant).groups()
    d = os.path.join(T, "runs", os.path.basename(OUT), f"{variant}-{case}-{rep}")  # benches in parallel never share a run
    shutil.rmtree(d, ignore_errors=True)
    for sub in [*"abcdnefh", "e40", "e2", "e3", "u", "h4", "hid", "sp"]:
        shutil.copytree(os.path.join(T, sub), os.path.join(d, sub))
    os.chmod(os.path.join(d, "u", "locked.txt"), 0)  # unreadable: one file cat cannot read
    spec = open(os.path.join(T, f"case-{case}.json")).read().replace(T, d)
    open(os.path.join(d, "spec.json"), "w").write(spec)
    p = subprocess.run([sys.executable, "-u", "-I", os.path.join(HERE, "step.py"), os.path.join(d, "spec.json")],
                       capture_output=True, text=True,
                       env={**os.environ, "K": k, "PROGRAMS": "1" if mode == "programs" else "0"})
    log = (p.stdout + p.stderr).replace(d, "<testdir>")
    os.makedirs(os.path.join(OUT, variant), exist_ok=True)
    open(os.path.join(OUT, variant, f"{case}-{rep}.jsonl"), "w").write(log)
    return score(variant, case, rep, log)


def score(variant, case, rep, log):
    """A run's row, from its events: the root's result, and what it took."""
    events = []
    for line in log.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass  # a provider's stderr, or a traceback
    n = lambda name, **kw: sum(e["event"] == name and all(e.get(a) == v for a, v in kw.items()) for e in events)
    results = [e["result"] for e in events if e["event"] == "result"]
    result = results[-1] if results else {"outcome": "provider-error" if n("provider-error") else "other", "answers": []}
    said = "\n".join(str(a.get("value")) for a in result.get("answers", []))
    if case in GIVEUP:
        right = result["outcome"] == "failed"
    else:
        right = result["outcome"] == "done" and all(w in said for w in EXPECT[case]) \
            and not any(w in said for w in EXCLUDE.get(case, []))
    return {"variant": variant, "case": case, "rep": rep, "right": right, "outcome": result["outcome"],
            "asks": n("ask"), "programs": n("program"), "refused": n("refused"), "frames": n("open"),
            "delegations": n("delegate"), "acts": n("act"), "answers": said[:300]}


if __name__ == "__main__":
    reps, variants = int(sys.argv[1]), sys.argv[2:]
    if not variants or not all(VARIANT.match(v) for v in variants):
        sys.exit(__doc__)
    cases = sorted(os.path.basename(c)[5:-5] for c in glob.glob(os.path.join(T, "case-*.json")))
    if os.environ.get("CASES"):  # some cases: CASES=find-eggs,nested
        cases = [c for c in cases if c in os.environ["CASES"].split(",")]
    os.makedirs(OUT, exist_ok=True)
    shutil.copy(os.path.join(HERE, "tools.json"), os.path.join(OUT, "tools.json"))
    jobs = [(v, c, r) for v in variants for c in cases for r in range(reps)]
    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("WORKERS", "2"))) as ex:  # few, under a rate limit
        res = list(ex.map(lambda j: one(*j), jobs))
    for v in variants:  # one file per variant, so a later bench of another variant into OUT keeps it
        json.dump([r for r in res if r["variant"] == v], open(os.path.join(OUT, f"results-{v}.json"), "w"), indent=1)
    print(f"{'case':12} {'variant':11} {'right':>5} | {'done':>4} {'failed':>6} {'other':>5} |"
          f" {'asks':>5} {'programs':>8} {'frames':>6} {'acts':>5} {'refused':>7}")
    for c in cases:
        for v in variants:
            rs = [r for r in res if r["case"] == c and r["variant"] == v]
            k, avg = (lambda o: sum(r["outcome"] == o for r in rs)), (lambda f: sum(r[f] for r in rs) / len(rs))
            print(f"{c:12} {v:11} {sum(r['right'] for r in rs):>3}/{len(rs)} | {k('done'):4} {k('failed'):6} "
                  f"{len(rs) - k('done') - k('failed'):5} | {avg('asks'):5.1f} {avg('programs'):8.1f} "
                  f"{avg('frames'):6.1f} {avg('acts'):5.1f} {sum(r['refused'] for r in rs):7}")
    for v in variants:
        rs = [r for r in res if r["variant"] == v]
        print(f"TOTAL        {v:11} {sum(r['right'] for r in rs):>3}/{len(rs)} {sum(r['asks'] for r in rs)/len(rs):5.1f} asks, "
              f"{sum(r['frames'] for r in rs)/len(rs):.1f} frames, {sum(r['refused'] for r in rs)} refused")
