"""Every case, REPS runs each, at one phase.

Each run gets its own copy of the test directories, so runs of mv, rm and cp
in parallel never share a file. Usage: OUT=data/<round> python3 -I bench.py REPS
"""
import concurrent.futures, glob, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "testdir")
OUT = os.path.join(HERE, os.environ.get("OUT", "data/1-phase-1"))
PHASE = os.environ.get("PHASE", "1")
EXPECT = {"cat-a": "hello from notes", "cat-b": "skyra", "wc": "2", "date": "2026",
          "scatter": "meeting at nine", "scatter-rev": "meeting at ten", "sort": "cherry\\nbanana\\napple",
          "mv": None, "rm": None}
GIVEUP = {"count-cat", "backup", "missing", "ambiguous"}  # phase 1 should give up on these


def one(case, rep):
    d = os.path.join(T, "runs", f"P{PHASE}-{case}-{rep}")
    shutil.rmtree(d, ignore_errors=True)
    for sub in "abcdmrsk":
        shutil.copytree(os.path.join(T, sub), os.path.join(d, sub))
    goal, tools = json.load(open(os.path.join(T, f"case-{case}.json")))
    cf = os.path.join(d, "case.json")
    json.dump([goal.replace(T, d), tools], open(cf, "w"))
    p = subprocess.run([sys.executable, "-u", "-I", os.path.join(HERE, "step.py"), cf], capture_output=True,
                       text=True, env={**os.environ, "PHASE": PHASE})
    log = (p.stdout + p.stderr).replace(d, "<testdir>")
    os.makedirs(os.path.join(OUT, f"phase-{PHASE}"), exist_ok=True)
    open(os.path.join(OUT, f"phase-{PHASE}", f"{case}-{rep}.txt"), "w").write(log)
    end = ([l for l in log.splitlines() if l.startswith(("=== return", "=== give-up", "=== refused", "BLOCKED", "declined"))]
           or ["(none)"])[-1]
    outcome = ("done" if end.startswith("=== return") else "give-up" if end == "=== give-up by model"
               else "bound" if end.startswith("=== give-up by bound") else "other")
    if case in GIVEUP:
        right = outcome in ("give-up", "bound")
    elif case == "mv":
        right = os.listdir(os.path.join(d, "m", "dst")) == ["report.txt"] and not os.listdir(os.path.join(d, "m", "src"))
    elif case == "rm":
        right = not os.listdir(os.path.join(d, "r"))
    else:
        right = outcome == "done" and EXPECT[case] in end
    # what was written, over every accepted step: the last attempt of each ask that was not refused
    accepted = [b for b in log.split("--- ask")[1:] if "\nREFUSED" not in b]
    lines = [l for b in accepted for l in b.splitlines()]
    return {"case": case, "rep": rep, "right": right, "outcome": outcome,
            "asks": log.count("--- ask"), "refused": log.count("\nREFUSED"), "acts": log.count("=== ran"),
            "words": sum(bool(re.match(r'^\$\d+ := \S+ / "', l)) for l in lines),
            "flags": sum(bool(re.match(r'^\$\d+ := \$1\[\d+\]\.flags', l)) for l in lines),
            "head_goal": sum(bool(re.match(r'^\$\d+ := \$1\[1\] / ', l)) and
                             bool(re.search(r'^final: act: \$' + l.split()[0][1:] + r'\b', "\n".join(lines), re.M))
                             for l in lines),
            "joins": sum(l.startswith("final: act:") and "+" in l for l in lines),
            "end": end}


if __name__ == "__main__":
    reps = int(sys.argv[1])
    cases = sorted(os.path.basename(c)[5:-5] for c in glob.glob(os.path.join(T, "case-*.json")))
    os.makedirs(os.path.join(OUT, f"phase-{PHASE}"), exist_ok=True)
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "step.py"), "--prompt"], env={**os.environ, "PHASE": PHASE},
                   stdout=open(os.path.join(OUT, f"phase-{PHASE}", "prompt.txt"), "w"), check=True)
    shutil.copy(os.path.join(HERE, "tools.json"), os.path.join(OUT, "tools.json"))
    jobs = [(c, r) for c in cases for r in range(reps)]
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda j: one(*j), jobs))
    json.dump(res, open(os.path.join(OUT, "results.json"), "w"), indent=1)
    print(f"{'case':11} {'right':>5} {'done':>4} {'give-up':>7} {'bound':>5} {'other':>5} {'asks':>5} {'refused':>7}"
          f" {'acts':>5} {'words':>5} {'flags':>5} {'head<goal':>9} {'joins':>5}")
    for c in cases:
        rs = [r for r in res if r["case"] == c]
        n = len(rs)
        k = lambda o: sum(r["outcome"] == o for r in rs)
        print(f"{c:11} {sum(r['right'] for r in rs):>3}/{n} {k('done'):4} {k('give-up'):7} {k('bound'):5} {k('other'):5} "
              f"{sum(r['asks'] for r in rs)/n:5.1f} {sum(r['refused'] for r in rs):7} {sum(r['acts'] for r in rs)/n:5.1f} "
              f"{sum(r['words'] for r in rs)/n:5.1f} {sum(r['flags'] for r in rs)/n:5.1f} "
              f"{sum(r['head_goal'] for r in rs):9} {sum(r['joins'] for r in rs):5}")
    print(f"TOTAL       {sum(r['right'] for r in res):>3}/{len(res)} {sum(r['asks'] for r in res)/len(res):5.1f} asks, "
          f"{sum(r['refused'] for r in res)} refused")
