"""Run the unchanged 69 engine with a private Downloads spec and read-only tools."""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--resume", type=Path, help="Replay a provider-interrupted trace, then continue unchanged")
    args = parser.parse_args()
    root, out = args.snapshot.resolve(), args.out.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.environ.setdefault("MODEL", "gpt-6.1-sol")
    spec = json.loads((HERE / "spec.template.json").read_text())
    spec["context"]["directory"] = str(root)
    (out / "spec.json").write_text(json.dumps(spec, indent=2) + "\n")
    sources = [*HERE.glob("*.py"), *HERE.glob("*.json"), *HERE.glob("prompts/*.txt")]
    manifest = {"started": datetime.datetime.now().astimezone().isoformat(), "model": os.environ["MODEL"],
                "effort": "high", "act_bound": 1, "snapshot": str(root),
                "cli": subprocess.run(["codex", "--version"], capture_output=True, text=True).stdout.strip(),
                "source_hashes": {str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}
    replay = []
    if args.resume:
        old = args.resume.resolve()
        old_manifest = json.loads((old / "manifest.json").read_text())
        if old_manifest["model"] != manifest["model"] or json.loads((old / "spec.json").read_text()) != spec:
            raise ValueError("resume must preserve model and exact spec")
        for name in ["frame.py", "step.py", "tools.json", "readers.py", "codex_provider.py", "codex-config.json", "codex-models.json"] + [str(p.relative_to(HERE)) for p in (HERE / "prompts").glob("*.txt")]:
            if old_manifest["source_hashes"][name] != manifest["source_hashes"][name]:
                raise ValueError(f"resume source changed: {name}")
        old_events = [json.loads(l) for l in (old / "trace.jsonl").read_text().splitlines()]
        if old_events[-1]["event"] != "provider-error": raise ValueError("resume requires provider-interrupted trace")
        replay = [e for e in old_events if e["event"] in ("ask", "act")]
        manifest["replayed_from"] = str(old)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    # Archive exactly what generated this run, independently of later repository edits.
    for p in sources:
        dest = out / "source" / p.relative_to(HERE)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(p.read_bytes())
    engine = runpy.run_path(str(HERE / "step.py"))
    Readers = runpy.run_path(str(HERE / "readers.py"))["Readers"]
    reader = Readers(root, root.parent / "snapshot-manifest.json")
    replay_index = 0
    replayed_asks = 0
    def ask(system, prompt):
        nonlocal replay_index, replayed_asks
        if replay_index < len(replay):
            e = replay[replay_index]
            assert e["event"] == "ask", "replay diverged: expected tool call"
            assert e["prompt_sha256"] == hashlib.sha256(system.encode()).hexdigest(), "replay prompt changed"
            replay_index += 1
            replayed_asks += 1
            return e["step"]
        return engine["ask"](system, prompt)
    def execute(argv):
        nonlocal replay_index
        if replay_index < len(replay):
            e = replay[replay_index]
            assert e["event"] == "act" and e["argv"] == argv, "replay tool invocation changed"
            replay_index += 1
            return e["result"]
        return reader.execute(argv)
    runner = engine["Runner"](root, ask_fn=ask, execute=execute)
    result = None
    with (out / "trace.jsonl").open("w", buffering=1) as log, contextlib.redirect_stdout(log):
        try:
            result = runner.run(spec)
            runner.emit("result", result=result)
        except engine["InfrastructureError"] as e:
            runner.emit("provider-error", message=str(e))
        except Exception as e:
            runner.emit("harness-error", type=type(e).__name__, message=str(e))
            raise
    if result:
        (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    frames = [e for e in runner.events if e["event"] == "open"]
    depth = {}
    for e in frames: depth[e["frame"]] = 1 if e["parent"] is None else depth[e["parent"]] + 1
    summary = {"outcome": result["outcome"] if result else "provider-error", "asks": runner.calls,
               "replayed_asks": replayed_asks, "new_provider_asks": runner.calls - replayed_asks,
               "agent_frames": len(frames), "agent_depth": max(depth.values(), default=0),
               "delegate_frames": sum(e["kind"] == "delegate" for e in frames),
               "tool_calls": sum(e["event"] == "act" for e in runner.events),
               "rejected_steps": sum(e["event"] == "refused" for e in runner.events),
               "tools_used": sorted({e["argv"][0] for e in runner.events if e["event"] == "act"}),
               "finished": datetime.datetime.now().astimezone().isoformat()}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
