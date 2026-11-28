"""Check kind/phase and child authority invariants against recorded live events."""
import json
from pathlib import Path
import sys


def audit(path, k=1):
    frames = {}
    phases = {}
    counts = {f"{kind}-{phase}": 0 for kind in ("act", "delegate") for phase in ("substitute", "assert")}
    for line in Path(path).read_text().splitlines():
        e = json.loads(line)
        event, fid = e["event"], e.get("frame")
        if event == "open":
            tools = set(e["spec"]["tools"])
            assert tools
            assert e["kind"] == ("act" if len(tools) <= k else "delegate")
            assert e["phase"] == "substitute"
            if e["parent"] is not None:
                assert tools < set(frames[e["parent"]]["spec"]["tools"])
            frames[fid], phases[fid] = e, "substitute"
        elif event == "ask":
            assert e["kind"] == frames[fid]["kind"]
            assert e["phase"] == phases[fid]
            counts[e["kind"] + "-" + e["phase"]] += 1
        elif event == "give-up":
            assert phases[fid] == "substitute"
            phases[fid] = "assert"
        elif event == "resume":
            assert e["from_phase"] == phases[fid]
            assert e["phase"] == "substitute"
            phases[fid] = "substitute"
        elif event in ("act", "delegate"):
            assert frames[fid]["kind"] == event
            assert e["phase"] == phases[fid]
        elif event == "return":
            assert e["phase"] == phases[fid]
            if e["result"]["outcome"] == "failed":
                assert phases[fid] == "assert"
    return {"log": str(path), "frames": len(frames), "asks": counts, "invariants": "passed"}


if __name__ == "__main__":
    for name in sys.argv[1:]:
        path = Path(name)
        manifest = json.loads((path / "manifest.json").read_text())
        for log in sorted(path.glob("*.jsonl")):
            print(json.dumps(audit(log, manifest["act_bound"])))
