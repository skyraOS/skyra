"""Run experiment 76: 75's, with each kind of frame on its own model (DELEGATE, ACT: "provider:model")."""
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


def resume_point(events):
    """The recorded asks and calls to replay when resuming a trace: all of them after a provider
    error; after a refusal-bound stop, those before the turn that met the bound, so that frame is
    asked afresh from that turn and everything before it replays as it ran. None if neither."""
    recorded = [e for e in events if e["event"] in ("ask", "act")]
    stop = next((e for e in events if e["event"] == "stop"), None)
    if events and events[-1]["event"] == "provider-error":
        return recorded, "provider-error"
    if not stop or stop["result"].get("evidence") not in ("refusal-bound", "inspection-refusal-bound"):
        return None, None
    last = [e for e in events if e["event"] == "refused"][-1]
    inspection = stop["result"]["evidence"] == "inspection-refusal-bound"
    turn = max(i for i, e in enumerate(recorded) if e["event"] == "ask" and e["frame"] == last["frame"]
               and e["attempt"] == 1 and e["inspection"] == inspection)
    return recorded[:turn], stop["result"]["evidence"]


def replayer(replay, ask, execute):
    """ask and execute that first return a trace's recorded asks and tool calls, in order, checking each
    matches, then go live. A program replays as it ran: skyra-act is deterministic given its arrivals,
    and the calls inside it are recorded as ordinary act events."""
    state = {"index": 0, "asks": 0}
    def replay_ask(system, prompt, kind):
        if state["index"] < len(replay):
            e = replay[state["index"]]
            assert e["event"] == "ask", "replay diverged: expected tool call"
            assert e["prompt_sha256"] == hashlib.sha256(system.encode()).hexdigest(), "replay prompt changed"
            assert e["frame_sha256"] == hashlib.sha256(prompt.encode()).hexdigest(), "replay frame changed"
            state["index"] += 1
            state["asks"] += 1
            return e["step"]
        return ask(system, prompt, kind)
    def replay_execute(argv):
        if state["index"] < len(replay):
            e = replay[state["index"]]
            assert e["event"] == "act" and e["argv"] == argv, "replay tool invocation changed"
            state["index"] += 1
            return e["result"]
        return execute(argv)
    return replay_ask, replay_execute, state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--resume", type=Path, help="Replay a trace stopped by a provider error or a refusal bound, then continue unchanged")
    parser.add_argument("--extend-retries", action="store_true", help="Resume a refusal-bound run with the sole engine change of three retries to six")
    args = parser.parse_args()
    if args.extend_retries and not args.resume:
        parser.error("--extend-retries requires --resume")
    root, out = args.snapshot.resolve(), args.out.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    provider = os.environ.setdefault("PROVIDER", "codex")
    programs = os.environ.setdefault("PROGRAMS", "1") == "1"
    act = HERE / "skyra-act"
    library = subprocess.run([str(act), "-doc"], input='{"held": {"1": {}}, "next": 2}', capture_output=True,
                             text=True, check=True).stdout.split()[1].rstrip(".")  # "Library act-0.4. ..."
    os.environ.setdefault("MODEL", {"codex": "gpt-6.1-sol", "claude": "claude-opus-5-5"}[provider])
    spec = json.loads((HERE / "spec.template.json").read_text())
    spec["context"]["directory"] = str(root)
    (out / "spec.json").write_text(json.dumps(spec, indent=2) + "\n")
    sources = [*HERE.glob("*.py"), *HERE.glob("*.json"), *HERE.glob("prompts/*.txt")]
    routes = {k: os.environ.get(k.upper(), f"{provider}:{os.environ['MODEL']}") for k in ("delegate", "act")}
    manifest = {"started": datetime.datetime.now().astimezone().isoformat(), "provider": provider, "model": os.environ["MODEL"],
                "routes": routes,
                "effort": "high", "act_bound": 1, "snapshot": str(root),
                "programs": programs, "library": library, "skyra_act_sha256": hashlib.sha256(act.read_bytes()).hexdigest(),
                "cli": {p: subprocess.run([p, "--version"], capture_output=True, text=True).stdout.strip()
                        for p in sorted({r.split(":")[0] for r in routes.values()})},
                "source_hashes": {str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}
    replay = []
    if args.resume:
        old = args.resume.resolve()
        old_manifest = json.loads((old / "manifest.json").read_text())
        if old_manifest["routes"] != manifest["routes"] or json.loads((old / "spec.json").read_text()) != spec:
            raise ValueError("resume must preserve model and exact spec")
        if any(old_manifest.get(k) != manifest[k] for k in ("programs", "library", "skyra_act_sha256")):
            raise ValueError("resume must preserve programs and the library")
        for name in ["frame.py", "step.py", "tools.json", "readers.py", "claude_provider.py", "codex_provider.py", "codex-config.json", "codex-models.json"] + [str(p.relative_to(HERE)) for p in (HERE / "prompts").glob("*.txt")]:
            if old_manifest["source_hashes"][name] != manifest["source_hashes"][name]:
                if args.extend_retries and name == "step.py":
                    previous = (old / "source" / name).read_text()
                    if hashlib.sha256((old / "source" / name).read_bytes()).hexdigest() != old_manifest["source_hashes"][name]:
                        raise ValueError("archived engine hash mismatch")
                    if previous.count("range(3)") == 2 and previous.replace("range(3)", "range(6)") == (HERE / name).read_text():
                        continue
                raise ValueError(f"resume source changed: {name}")
        old_events = [json.loads(l) for l in (old / "trace.jsonl").read_text().splitlines()]
        if args.extend_retries:
            if not any(e["event"] == "stop" and e["result"].get("evidence") in ("refusal-bound", "inspection-refusal-bound") for e in old_events):
                raise ValueError("retry extension requires a refusal-bound trace")
            manifest["retry_extension"] = {"from": 3, "to": 6}
            replay = [e for e in old_events if e["event"] in ("ask", "act")]
        else:
            replay, after = resume_point(old_events)
            if replay is None:
                raise ValueError("resume requires a provider-interrupted or refusal-bound trace")
            manifest["resumed_after"] = after  # after a refusal bound, the bounded frame's turn is asked afresh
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
    ask, execute, replayed = replayer(replay, engine["ask"], reader.execute)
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
    replayed_asks = replayed["asks"]
    summary = {"outcome": result["outcome"] if result else "provider-error", "asks": runner.calls,
               "replayed_asks": replayed_asks, "new_provider_asks": runner.calls - replayed_asks,
               "agent_frames": len(frames), "agent_depth": max(depth.values(), default=0),
               "delegate_frames": sum(e["kind"] == "delegate" for e in frames),
               "tool_calls": sum(e["event"] == "act" for e in runner.events),
               "program_tool_calls": sum(e["event"] == "act" and e.get("program", False) for e in runner.events),
               "programs": sum(e["event"] == "program" for e in runner.events),
               "program_delegations": sum(e["event"] == "delegate" and e.get("program", False) for e in runner.events),
               "rejected_steps": sum(e["event"] == "refused" for e in runner.events),
               "intermediate_results": sum(e["event"] == "intermediate" for e in runner.events),
               "check_ins": sum(e["event"] == "check-in" for e in runner.events),
               "continues": sum(e["event"] == "inspection-decision" and e["decision"] == "continue" for e in runner.events),
               "halted_frames": sum(e["event"] == "halted" for e in runner.events),
               "sleeps": sum(e["event"] == "sleep" for e in runner.events),
               "wakes": sum(e["event"] == "wake" for e in runner.events),
               "max_frame_transitions": max((s.transitions for s in runner.states.values()), default=0),
               "tools_used": sorted({e["argv"][0] for e in runner.events if e["event"] == "act"}),
               "finished": datetime.datetime.now().astimezone().isoformat()}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
