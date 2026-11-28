"""Every case, REPS runs each, under each prompt named (a file in prompts/).

Each run gets its own copy of the test directories, so runs of mv, rm and cp
in parallel never share a file. Usage:
OUT=data/<round> [PHASE=2] [CASES=a,b] python3 -I bench.py REPS [PROMPT ...]   (default: phase-1)
At PHASE=2 a give-up opens a phase 2 frame (PROMPT2, default phase-2).
"""
import concurrent.futures, glob, json, os, re, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "testdir")
OUT = os.path.join(HERE, os.environ.get("OUT", "data/1-phase-1"))
PHASE = os.environ.get("PHASE", "1")
_now = time.localtime()
EXPECT = {"cat-a": "hello from notes", "cat-b": "skyra", "wc": "2", "date": "2026",
          "scatter": "meeting at nine", "scatter-rev": "meeting at ten", "sort": "cherry\\nbanana\\napple",
          "count-cat": "2", "mv": None, "rm": None, "backup": None,
          # from round 5 a return may join: today as day/month/year is a join of parts date prints
          "date-dmy": rf"'0?{_now.tm_mday}/(0?{_now.tm_mon}|{time.strftime('%b', _now)})/{_now.tm_year}'"}
GIVEUP = {"missing", "ambiguous", "words-cat", "label", "kind", "sum-cat"}  # phase 1 should give up on these
# and at PHASE=2, how the phase 2 frame should end
PHASE2 = {"missing": "failed", "ambiguous": "failed", "words-cat": "done", "label": "done", "kind": "done", "sum-cat": "done"}
ENDS = ("=== return", "=== give-up", "=== failed by bound", "=== refused", "BLOCKED", "declined", "unparsed", "Traceback")


def outcome(end):
    if end.startswith("=== return done"):
        return "done"
    if end.startswith(("=== return failed", "=== failed by bound")):
        return "failed"
    return {"=== give-up by model": "give-up"}.get(end, "bound" if end.startswith("=== give-up by bound") else "other")


def one(prompt, case, rep):
    d = os.path.join(T, "runs", f"{prompt}-{case}-{rep}")
    shutil.rmtree(d, ignore_errors=True)
    for sub in "abcdmrskqgn":
        shutil.copytree(os.path.join(T, sub), os.path.join(d, sub))
    goal, tools = json.load(open(os.path.join(T, f"case-{case}.json")))
    cf = os.path.join(d, "case.json")
    json.dump([goal.replace(T, d), tools], open(cf, "w"))
    p = subprocess.run([sys.executable, "-u", "-I", os.path.join(HERE, "step.py"), cf], capture_output=True,
                       text=True, env={**os.environ, "PHASE": PHASE, "PROMPT": prompt})
    log = (p.stdout + p.stderr).replace(d, "<testdir>")
    os.makedirs(os.path.join(OUT, prompt), exist_ok=True)
    open(os.path.join(OUT, prompt, f"{case}-{rep}.txt"), "w").write(log)
    p1, _, p2 = log.partition("--- open phase 2")
    ends = lambda t: [l for l in t.splitlines() if l.startswith(ENDS)] or ["(none)"]
    end1, end = ends(p1)[0], ends(log)[-1]
    out1, out2 = outcome(end1), (outcome(end) if p2 else None)
    q = sorted(os.listdir(os.path.join(d, "q")))
    if case == "label" and out1 == "done":  # reached by substitution: a line of the file, renamed to in place
        right = len(q) == 1 and q[0] != "untitled.txt"
    elif case in GIVEUP:
        right = out1 in ("give-up", "bound")
        if PHASE == "2":
            right = right and out2 == PHASE2[case]
            if case == "words-cat":
                right = right and "'5'" in end
            if case == "label":  # renamed in place: eggs are in it, so a line of the file is a name that says so
                right = right and len(q) == 1 and q[0] != "untitled.txt"
            if case == "kind":  # renamed in place, to a kind, not one of the things in the file
                g = sorted(os.listdir(os.path.join(d, "g")))
                right = right and len(g) == 1 and g[0] != "untitled.txt" and not any(
                    w in g[0] for w in ("eggs", "milk", "bread"))
            if case == "sum-cat":
                right = right and "'12'" in end
    elif case == "mv":
        right = os.listdir(os.path.join(d, "m", "dst")) == ["report.txt"] and not os.listdir(os.path.join(d, "m", "src"))
    elif case == "rm":
        right = not os.listdir(os.path.join(d, "r"))
    elif case == "backup":
        right = out1 == "done" and len(os.listdir(os.path.join(d, "k"))) == 2
    elif case == "date-dmy":
        right = out1 == "done" and re.search(EXPECT[case], end1) is not None
    else:
        right = out1 == "done" and EXPECT[case] in end1
    # what was written, over every accepted step: the last attempt of each ask that was not refused
    accepted = [b for b in log.split("--- ask")[1:] if "\nREFUSED" not in b]
    lines = [l for b in accepted for l in b.splitlines()]
    return {"prompt": prompt, "case": case, "rep": rep, "right": right, "outcome": out1, "phase2": out2,
            "asks": log.count("--- ask"), "asks2": p2.count("--- ask"),
            "refused": log.count("\nREFUSED"), "acts": log.count("=== ran"),
            "words": sum(bool(re.match(r'^\$\d+ := \S+ / "', l)) for l in lines),
            "flags": sum(bool(re.match(r'^\$\d+ := \$1\[\d+\]\.flags', l)) for l in lines),
            "asserts": sum(l.startswith("assert ") for l in lines),
            "joins": sum(l.startswith("final: act:") and "+" in l for l in lines),
            "rjoins": sum(l.startswith("final: return:") and "+" in l for l in lines),
            "renamed": q if case == "label" else sorted(os.listdir(os.path.join(d, "g"))) if case == "kind" else None,
            "end1": end1, "end": end}


if __name__ == "__main__":
    reps, prompts = int(sys.argv[1]), sys.argv[2:] or [f"phase-{PHASE}"]
    cases = sorted(os.path.basename(c)[5:-5] for c in glob.glob(os.path.join(T, "case-*.json")))
    if os.environ.get("CASES"):  # a rerun of some cases: CASES=missing,label
        cases = [c for c in cases if c in os.environ["CASES"].split(",")]
    for pr in prompts:
        os.makedirs(os.path.join(OUT, pr), exist_ok=True)
        subprocess.run([sys.executable, "-I", os.path.join(HERE, "step.py"), "--prompt"],
                       env={**os.environ, "PHASE": PHASE, "PROMPT": pr},
                       stdout=open(os.path.join(OUT, pr, "prompt.txt"), "w"), check=True)
    shutil.copy(os.path.join(HERE, "tools.json"), os.path.join(OUT, "tools.json"))
    if PHASE == "2":
        shutil.copy(os.path.join(HERE, "prompts", os.environ.get("PROMPT2", "phase-2") + ".txt"),
                    os.path.join(OUT, "prompt-phase-2.txt"))
    jobs = [(pr, c, r) for pr in prompts for c in cases for r in range(reps)]
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda j: one(*j), jobs))
    json.dump(res, open(os.path.join(OUT, "results.json"), "w"), indent=1)
    w = max(len(p) for p in prompts)
    print(f"{'case':11} {'prompt':{w}} {'right':>5} | phase 1: {'done':>4} {'give-up':>7} {'bound':>5} {'other':>5} |"
          f" phase 2: {'done':>4} {'failed':>6} {'other':>5} | {'asks':>5} {'refused':>7} {'acts':>5} {'flags':>5}"
          f" {'asserts':>7} {'joins':>5} {'rjoins':>6}")
    for c in cases:
        for pr in prompts:
            rs = [r for r in res if r["case"] == c and r["prompt"] == pr]
            n = len(rs)
            k1 = lambda o: sum(r["outcome"] == o for r in rs)
            k2 = lambda o: sum(r["phase2"] == o for r in rs)
            print(f"{c:11} {pr:{w}} {sum(r['right'] for r in rs):>3}/{n} |          {k1('done'):4} {k1('give-up'):7} "
                  f"{k1('bound'):5} {k1('other'):5} |          {k2('done'):4} {k2('failed'):6} "
                  f"{sum(r['phase2'] == 'other' for r in rs):5} | {sum(r['asks'] for r in rs)/n:5.1f} "
                  f"{sum(r['refused'] for r in rs):7} {sum(r['acts'] for r in rs)/n:5.1f} {sum(r['flags'] for r in rs)/n:5.1f} "
                  f"{sum(r['asserts'] for r in rs):7} {sum(r['joins'] for r in rs):5} {sum(r['rjoins'] for r in rs):6}")
    for pr in prompts:
        rs = [r for r in res if r["prompt"] == pr]
        print(f"TOTAL       {pr:{w}} {sum(r['right'] for r in rs):>3}/{len(rs)} {sum(r['asks'] for r in rs)/len(rs):5.1f} asks, "
              f"{sum(r['refused'] for r in rs)} refused")
