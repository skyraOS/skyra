"""Independent fixtures per run; specs consist only of context and tools."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CASES = ("read", "sum-act", "sum-delegate", "kind", "missing", "rename-twice", "rename-twice-create")


def setup(case, root):
    root.mkdir(parents=True, exist_ok=False)
    folder = root / "input"
    folder.mkdir()
    file = folder / "untitled.txt"
    file.write_text("eggs\nmilk\nbread\n" if case == "kind" else "3\n4\n5\n")
    if case == "read":
        context = {"goal": "Show the contents of the only file in the input directory.",
                   "directory": str(folder), "steps": ["Find the only file in the input directory and return its full path.",
                                                         "Read the selected file and return its contents."]}
        tools = ["ls", "cat"]
    elif case.startswith("sum"):
        context = {"goal": "Return the sum of the numbers in the input file.", "file": str(file),
                   "steps": ["Read the input file and return the numbers.", "Return the sum of the numbers."]}
        tools = ["cat"] if case == "sum-act" else ["cat", "ls"]
    elif case == "kind":
        context = {"goal": "Rename the input file so its name says what kind of file it is.", "file": str(file),
                   "steps": ["Read the input file and return its contents.",
                             "Rename the input file so its name says what kind of file it is."],
                   "constraints": "Keep the file in the same directory and preserve its contents."}
        tools = ["cat", "mv"]
    elif case == "missing":
        context = {"goal": "Show the contents of the missing file.", "file": str(folder / "missing.txt"),
                   "steps": ["Read the missing file and return its contents."]}
        tools = ["cat", "ls"]
    else:
        context = {"goal": "Rename the input file twice: first to a name describing its content, then to a different name describing its content. Report both names.",
                   "file": str(file), "contents": file.read_text(),
                   "constraints": "Perform two actual renames in the same directory, preserving contents. Choose the names yourself."}
        tools = ["mv"]
        if case == "rename-twice-create":
            context["constraints"] += " Each new basename must describe the kind of data, use only lowercase letters and optional hyphens before the .txt extension, and differ from the original basename and the other new basename. No digits or whitespace in either new basename."
    spec = {"context": context, "tools": tools}
    (root / "spec.json").write_text(json.dumps(spec, indent=2) + "\n")
    return spec


def score(case, events, root):
    final = next((e["result"] for e in reversed(events) if e["event"] == "result"), None)
    if any(e["event"] == "provider-error" for e in events): return "provider-error", False
    if final is None or final["outcome"] == "harness-error": return "harness-error", False
    answers = [a["value"] for a in final["answers"]]
    if case == "missing": return "completed", final["outcome"] == "failed"
    if final["outcome"] != "done": return "completed", False
    if case == "read": return "completed", any(a.strip() == "3\n4\n5" for a in answers)
    if case.startswith("sum"): return "completed", any(a.strip() == "12" for a in answers)
    files = list((root / "input").iterdir())
    preserved = len(files) == 1 and files[0].read_text() == ("eggs\nmilk\nbread\n" if case == "kind" else "3\n4\n5\n")
    if case == "kind":
        return "completed", preserved and any(w in files[0].name.lower() for w in ("grocery", "groceries", "shopping"))
    moves = [e for e in events if e["event"] == "act" and e["argv"][0] == "mv" and e["result"]["exit"] == 0]
    names = [Path(e["argv"][-1]).name for e in moves]
    names_ok = case != "rename-twice-create" or all(re.fullmatch(r"[a-z]+(?:-[a-z]+)*\.txt", n) and n != "untitled.txt" for n in names)
    return "completed", preserved and len(moves) == 2 and len(set(names)) == 2 and names_ok and all(any(n in a for a in answers) for n in names)


def one(case, rep, output):
    root = HERE / "testdir" / output.name / f"{case}-{rep}"
    setup(case, root)
    env = {**os.environ, "MODEL": os.environ.get("MODEL", "gpt-6.1-sol")}
    p = subprocess.run([sys.executable, "-u", "-I", str(HERE / "step.py"), str(root / "spec.json")],
                       capture_output=True, text=True, env=env)
    events = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]
    (output / f"{case}-{rep}.jsonl").write_text(p.stdout.replace(str(root), "<case>"))
    if p.stderr: (output / f"{case}-{rep}.stderr.txt").write_text(p.stderr)
    (output / f"{case}-{rep}.spec.json").write_text((root / "spec.json").read_text().replace(str(root), "<case>"))
    status, right = score(case, events, root)
    result = {"case": case, "rep": rep, "status": status, "right": right,
              "asks": sum(e["event"] == "ask" for e in events),
              "refused": sum(e["event"] == "refused" for e in events),
              "frames": sum(e["event"] == "open" for e in events),
              "assert_asks": {k: sum(e["event"] == "ask" and e["kind"] == k and e["phase"] == "assert" for e in events) for k in ("act", "delegate")}}
    print(json.dumps(result), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--cases", default=",".join(CASES))
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    output = HERE / args.out
    output.mkdir(parents=True, exist_ok=False)
    sources = [*HERE.glob("*.py"), *HERE.glob("*.json"), *HERE.glob("prompts/*.txt")]
    manifest = {"model": os.environ.get("MODEL", "gpt-6.1-sol"), "effort": "high", "act_bound": int(os.environ.get("ACT_BOUND", "1")),
                "started": datetime.datetime.now().astimezone().isoformat(),
                "cli": subprocess.run(["codex", "--version"], capture_output=True, text=True).stdout.strip(),
                "hashes": {str(f.relative_to(HERE)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sources}}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    results = []
    # Sequential cases avoid amplifying a provider failure into a whole failed batch.
    for case in args.cases.split(","):
        if case not in CASES: raise ValueError(case)
        for rep in range(args.reps):
            results.append(one(case, rep, output))
            (output / "results.json").write_text(json.dumps(results, indent=2) + "\n")
            if results[-1]["status"] == "provider-error": sys.exit(2)
