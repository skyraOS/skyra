"""69: explicit specs, narrowing delegation, and a phase reset after every invocation."""
import copy
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
core = runpy.run_path(str(HERE / "frame.py"))
Frame, Refused = core["Frame"], core["Refused"]
complete = runpy.run_path(str(HERE / "codex_provider.py"))["complete"]
PROMPTS = {(k, p): (HERE / "prompts" / f"{k}-{p}.txt").read_text().rstrip("\n")
           for k in ("act", "delegate") for p in ("substitute", "assert")}


class InfrastructureError(Exception):
    pass


def ask(system, prompt):
    try:
        reply = complete(system, prompt).strip()
    except SystemExit as e:
        raise InfrastructureError(str(e)) from e
    try:
        return json.JSONDecoder().raw_decode(reply[reply.find("{"):])[0]["step"]
    except (ValueError, KeyError, TypeError) as e:
        raise InfrastructureError(f"unparsed reply: {reply[:500]!r}") from e


class Runner:
    def __init__(self, cwd, ask_fn=ask, k=1, execute=None):
        self.cwd = Path(cwd).resolve()
        self.ask = ask_fn
        self.k = k
        self.execute = execute or self.exec_tool
        self.events = []
        self.calls = 0
        self.frames = 0

    def emit(self, event, **fields):
        item = {"event": event, **fields}
        self.events.append(item)
        print(json.dumps(item), flush=True)

    def exec_tool(self, argv):
        argv = [x for x in argv if x is not None]
        for arg in argv[1:]:
            if "/" in arg or arg == "..":
                path = Path(arg) if Path(arg).is_absolute() else self.cwd / arg
                if not path.resolve().is_relative_to(self.cwd):
                    return {"exit": 126, "stdout": "", "stderr": "path outside case directory"}
        try:
            p = subprocess.run(argv, capture_output=True, text=True, cwd=self.cwd,
                               stdin=subprocess.DEVNULL, timeout=10)
            return {"exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"exit": 126, "stdout": "", "stderr": str(e)}

    def run(self, spec, parent=None):
        self.frames += 1
        fid = self.frames
        f = Frame(spec["context"], spec["tools"], self.k)
        phase, phase_steps = "substitute", 0
        self.emit("open", frame=fid, parent=parent, kind=f.kind, phase=phase, spec=spec)
        # Overall bounds stay independent of phase resets; repeated give-ups cannot evade them.
        for transition in range(24):
            if self.calls >= 128:
                return self.stop(fid, "run-bound")
            system = PROMPTS[f.kind, phase]
            prompt = f.render()
            for attempt in range(3):
                if self.calls >= 128:
                    return self.stop(fid, "run-bound")
                self.calls += 1
                step = self.ask(system, prompt)
                self.emit("ask", frame=fid, kind=f.kind, phase=phase, attempt=attempt + 1,
                          prompt_sha256=hashlib.sha256(system.encode()).hexdigest(), step=step)
                try:
                    # Refused attempts must not mutate the frame.
                    candidate = copy.deepcopy(f)
                    op, parts = candidate.check(step, phase)
                    f = candidate
                    break
                except Refused as e:
                    self.emit("refused", frame=fid, code=e.code, why=e.why)
                    prompt = f.render() + f"\n\nYour step was refused: {e.code}: {e.why}\nThe step:\n{step}"
            else:
                return self.stop(fid, "refusal-bound")
            phase_steps += 1
            if op == "give-up":
                self.emit("give-up", frame=fid, kind=f.kind, cause="model")
                phase, phase_steps = "assert", 0
                continue
            if op in ("done", "failed"):
                result = {"outcome": op, "evidence": parts[0][1],
                          "answers": [{"goal": g, "value": a} for g, a in parts[1:]]}
                self.emit("return", frame=fid, kind=f.kind, phase=phase, result=result)
                return result
            if op == "delegate":
                self.emit("delegate", frame=fid, phase=phase, child_spec=parts)
                arrival = self.run(parts, parent=fid)
                if arrival["outcome"] == "harness-error":
                    return self.stop(fid, "child-harness-error")
            else:
                arrival = self.execute(parts)
                self.emit("act", frame=fid, phase=phase, argv=parts, result=arrival)
            f.held[f.next] = arrival
            f.next += 1
            # A completed invocation always removes assertion capability.
            self.emit("resume", frame=fid, kind=f.kind, from_phase=phase, phase="substitute")
            phase = "substitute"
            if phase_steps >= 6:
                self.emit("give-up", frame=fid, kind=f.kind, cause="phase-bound")
                phase, phase_steps = "assert", 0
            elif self.events[-1]["from_phase"] == "assert":
                phase_steps = 0
        return self.stop(fid, "frame-bound")

    def stop(self, fid, cause):
        result = {"outcome": "harness-error", "evidence": cause, "answers": []}
        self.emit("stop", frame=fid, result=result)
        return result


if __name__ == "__main__":
    case = Path(sys.argv[1]).resolve()
    spec = json.loads(case.read_text())
    runner = Runner(case.parent, k=int(os.environ.get("ACT_BOUND", "1")))
    try:
        result = runner.run(spec)
    except InfrastructureError as e:
        runner.emit("provider-error", message=str(e))
        sys.exit(2)
    runner.emit("result", result=result)
