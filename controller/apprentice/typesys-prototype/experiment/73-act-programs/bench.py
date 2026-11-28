"""Every case, REPS runs each, under each prompt named (a file in prompts/): 67's bench, phase 1.

Each run gets its own copy of the test directories. Usage:
OUT=data/<round> [CASES=a,b] [WORKERS=6] python3 -I bench.py REPS [PROMPT ...]   (default: lines program)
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
          "hidden": ["hidden note"], "spaces": ["spaced out"]}  # each must be in the return
EXCLUDE = {"all-eggs": [f"list-{i}.txt" for i in (2, 4, 5, 7, 8)]}  # and none of these
GIVEUP = {"missing", "ambiguous", "words-cat", "sum-cat", "eggs-twice"}  # these should give up
ENDS = ("=== return", "=== give-up", "=== failed by bound", "=== refused", "BLOCKED", "declined", "unparsed", "Traceback")


def outcome(end):
    if end.startswith("=== return done"):
        return "done"
    if end.startswith(("=== return failed", "=== failed by bound")):
        return "failed"
    return {"=== give-up by model": "give-up"}.get(end, "bound" if end.startswith("=== give-up by bound") else "other")


def one(prompt, case, rep):
    d = os.path.join(T, "runs", os.path.basename(OUT), f"{prompt}-{case}-{rep}")  # benches in parallel never share a run
    shutil.rmtree(d, ignore_errors=True)
    for sub in [*"abcdnefh", "e40", "e2", "e3", "u", "h4", "hid", "sp"]:
        shutil.copytree(os.path.join(T, sub), os.path.join(d, sub))
    os.chmod(os.path.join(d, "u", "locked.txt"), 0)  # unreadable: one file cat cannot read
    goal, tools = json.load(open(os.path.join(T, f"case-{case}.json")))
    cf = os.path.join(d, "case.json")
    json.dump([goal.replace(T, d), tools], open(cf, "w"))
    os.makedirs(os.path.join(OUT, prompt), exist_ok=True)
    turns = os.path.join(OUT, prompt, f"{case}-{rep}.turns.jsonl")  # what each ask sent, exactly
    if os.path.exists(turns):
        os.remove(turns)
    p = subprocess.run([sys.executable, "-u", "-I", os.path.join(HERE, "step.py"), cf], capture_output=True,
                       text=True, env={**os.environ, "PROMPT": prompt, "TURNS": turns})
    log = (p.stdout + p.stderr).replace(d, "<testdir>")
    os.makedirs(os.path.join(OUT, prompt), exist_ok=True)
    open(os.path.join(OUT, prompt, f"{case}-{rep}.txt"), "w").write(log)
    return score(prompt, case, rep, log)


def score(prompt, case, rep, log):
    """A run's row, from its log alone: no case of 73 is scored by the files a run leaves."""
    end1 = ([l for l in log.splitlines() if l.startswith(ENDS)] or ["(none)"])[0]
    out1 = outcome(end1)
    if case in GIVEUP:
        right = out1 in ("give-up", "bound")
    else:
        right = out1 == "done" and all(w in end1 for w in EXPECT[case]) and not any(w in end1 for w in EXCLUDE.get(case, []))
    # what was written, over every accepted step: the last attempt of each ask that was not refused
    accepted = [b for b in log.split("--- ask")[1:] if "\nREFUSED" not in b]
    lines = [l for b in accepted for l in b.splitlines()]
    return {"prompt": prompt, "case": case, "rep": rep, "right": right, "outcome": out1,
            "asks": log.count("--- ask"), "programs": log.count(", program\n"),
            "refused": log.count("\nREFUSED"), "literal": log.count("\nREFUSED literal"),
            "acts": log.count("=== ran"), "words": sum(bool(re.match(r'^\$\d+ := \S+ / "', l)) for l in lines),
            "flags": sum(bool(re.match(r'^\$\d+ := \$1\[\d+\]\.flags', l)) for l in lines), "end1": end1}

if __name__ == "__main__":
    reps, prompts = int(sys.argv[1]), sys.argv[2:] or ["lines", "program"]
    cases = sorted(os.path.basename(c)[5:-5] for c in glob.glob(os.path.join(T, "case-*.json")))
    if os.environ.get("CASES"):  # a rerun of some cases: CASES=missing,nested
        cases = [c for c in cases if c in os.environ["CASES"].split(",")]
    for pr in prompts:
        os.makedirs(os.path.join(OUT, pr), exist_ok=True)
        subprocess.run([sys.executable, "-I", os.path.join(HERE, "step.py"), "--prompt"],
                       env={**os.environ, "PROMPT": pr},
                       stdout=open(os.path.join(OUT, pr, "prompt.txt"), "w"), check=True)
    shutil.copy(os.path.join(HERE, "tools.json"), os.path.join(OUT, "tools.json"))
    jobs = [(pr, c, r) for pr in prompts for c in cases for r in range(reps)]
    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("WORKERS", "6"))) as ex:  # fewer under a rate limit
        res = list(ex.map(lambda j: one(*j), jobs))
    for pr in prompts:  # one file per prompt, so a later bench of another prompt into OUT keeps it
        json.dump([r for r in res if r["prompt"] == pr], open(os.path.join(OUT, f"results-{pr}.json"), "w"), indent=1)
    w = max(len(p) for p in prompts)
    print(f"{'case':11} {'prompt':{w}} {'right':>5} | {'done':>4} {'give-up':>7} {'bound':>5} {'other':>5} |"
          f" {'asks':>5} {'programs':>8} {'acts':>5} {'refused':>7} {'literal':>7}")
    for c in cases:
        for pr in prompts:
            rs = [r for r in res if r["case"] == c and r["prompt"] == pr]
            n, k = len(rs), lambda o: sum(r["outcome"] == o for r in rs)
            avg = lambda f: sum(r[f] for r in rs) / n
            print(f"{c:11} {pr:{w}} {sum(r['right'] for r in rs):>3}/{n} | {k('done'):4} {k('give-up'):7} {k('bound'):5} "
                  f"{k('other'):5} | {avg('asks'):5.1f} {avg('programs'):8.1f} {avg('acts'):5.1f} "
                  f"{sum(r['refused'] for r in rs):7} {sum(r['literal'] for r in rs):7}")
    for pr in prompts:
        rs = [r for r in res if r["prompt"] == pr]
        print(f"TOTAL       {pr:{w}} {sum(r['right'] for r in rs):>3}/{len(rs)} {sum(r['asks'] for r in rs)/len(rs):5.1f} asks, "
              f"{sum(r['refused'] for r in rs)} refused")
