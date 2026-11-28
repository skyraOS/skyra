"""72: cooperative concurrency, intermediate arrivals, event sleep and supervision."""
from collections import deque
import copy
import hashlib
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
core = runpy.run_path(str(HERE / "frame.py"))
Frame, Refused = core["Frame"], core["Refused"]
PROVIDER = __import__("os").environ.get("PROVIDER", "codex")
complete = runpy.run_path(str(HERE / f"{PROVIDER}_provider.py"))["complete"]
PROMPTS = {(k, p): (HERE / "prompts" / f"{k}-{p}.txt").read_text().rstrip("\n")
           for k in ("act", "delegate") for p in ("substitute", "assert")}
TERMINAL = {"done", "failed", "halted", "cancelled", "error"}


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


class State:
    def __init__(self, fid, spec, parent, k, allowance):
        self.id, self.spec, self.parent = fid, copy.deepcopy(spec), parent
        self.frame = Frame(spec["context"], spec["tools"], k)
        self.phase, self.phase_steps = "substitute", 0
        self.status, self.before_check = "runnable", None
        self.allowance, self.used, self.transitions = allowance, 0, 0
        self.children, self.inbox, self.inspections = [], deque(), deque()
        self.sequence, self.outputs = 0, []


class Runner:
    def __init__(self, cwd, ask_fn=ask, k=1, execute=None, max_asks=128):
        self.cwd, self.ask, self.k = Path(cwd).resolve(), ask_fn, k
        if k < 1: raise ValueError("act bound must be positive")
        self.execute = execute or runpy.run_path(str(HERE / "readers.py"))["Readers"](self.cwd).execute
        self.max_asks = max_asks
        self.events, self.states = [], {}
        self.ready, self.queued = deque(), set()
        self.calls, self.frames, self.result = 0, 0, None

    def emit(self, event, **fields):
        value = {"event": event, **fields}
        self.events.append(value)
        print(json.dumps(value), flush=True)

    def enqueue(self, state):
        if state.status in TERMINAL or state.status == "check-in": return
        if state.id not in self.queued and (state.status == "runnable" or state.inspections or state.inbox):
            self.ready.append(state.id)
            self.queued.add(state.id)

    def open(self, spec, parent=None, allowance=None):
        self.frames += 1
        s = State(self.frames, spec, parent, self.k, allowance)
        self.states[s.id] = s
        if parent is not None: self.states[parent].children.append(s.id)
        self.emit("open", frame=s.id, parent=parent, kind=s.frame.kind, phase=s.phase,
                  spec=spec, check_in=allowance)
        self.enqueue(s)
        return s

    def append_arrival(self, s, value):
        n = s.frame.next
        s.frame.held[n] = copy.deepcopy(value)
        s.frame.next += 1
        self.emit("arrival", frame=s.id, level=n, value=value)

    def deliver(self, s, value):
        if s.status in TERMINAL: raise RuntimeError("cannot deliver to a terminal parent")
        s.inbox.append(copy.deepcopy(value))
        self.emit("queued", frame=s.id, child_id=value.get("child_id"), sequence=value.get("sequence"), outcome=value.get("outcome"))
        if s.status == "sleeping":
            s.status = "runnable"
            self.emit("wake", frame=s.id, cause="arrival")
        self.enqueue(s)

    def drain(self, s):
        if s.inbox:
            while s.inbox: self.append_arrival(s, s.inbox.popleft())
            s.phase, s.phase_steps, s.status = "substitute", 0, "runnable"
            self.emit("resume", frame=s.id, kind=s.frame.kind, phase="substitute", cause="arrival")

    def live_children(self, s):
        return [self.states[c] for c in s.children if self.states[c].status not in TERMINAL]

    def render(self, s):
        children = [{"child_id": f"child-{c}", "status": self.states[c].status,
                     "last_sequence": self.states[c].sequence} for c in s.children]
        return s.frame.render() + "\nChildren (scheduler state): " + json.dumps(children)

    def request(self, s, prompt, inspection=False, attempt=1):
        if self.calls >= self.max_asks: raise RuntimeError("run-bound")
        phase = "substitute" if inspection else s.phase
        system = PROMPTS[s.frame.kind, phase]
        self.calls += 1
        step = self.ask(system, prompt)
        self.emit("ask", frame=s.id, kind=s.frame.kind, phase=phase, inspection=inspection,
                  attempt=attempt, prompt_sha256=hashlib.sha256(system.encode()).hexdigest(),
                  frame_sha256=hashlib.sha256(prompt.encode()).hexdigest(), step=step)
        return step

    def checkpoint(self, s):
        return {"input": copy.deepcopy(s.spec), "phase": s.phase, "transitions": s.transitions,
                "frame": s.frame.render(), "bindings": [{"level": n, "value": v} for n, v in sorted(s.frame.held.items())],
                "results": copy.deepcopy(s.outputs), "pending_arrivals": list(s.inbox),
                "children": [{"child_id": f"child-{c}", "status": self.states[c].status} for c in s.children]}

    def supervise(self, s):
        if s.parent is None or s.status in TERMINAL or s.status == "check-in": return
        if s.used >= s.allowance:
            s.before_check, s.status = s.status, "check-in"
            parent = self.states[s.parent]
            parent.inspections.append(s.id)
            self.emit("check-in", frame=s.id, parent=s.parent, transitions=s.transitions, allowance=s.allowance)
            self.enqueue(parent)

    def halt(self, parent, child):
        snapshot = self.checkpoint(child)
        def cancel(s, top=False):
            for c in s.children:
                if self.states[c].status not in TERMINAL: cancel(self.states[c])
            s.status = "halted" if top else "cancelled"
            self.emit("halted" if top else "cancelled", frame=s.id, by=parent.id)
        cancel(child, True)
        child.sequence += 1
        value = {"child_id": f"child-{child.id}", "sequence": child.sequence, "outcome": "halted",
                 "status": "halted", "checkpoint": snapshot}
        self.deliver(parent, value)

    def inspect(self, parent):
        cid = parent.inspections.popleft()
        child = self.states[cid]
        if child.status != "check-in": return
        # This value is never inserted into the parent's persistent bindings/history.
        view = {"child_id": f"child-{cid}", "checkpoint": self.checkpoint(child)}
        original = self.render(parent)
        durable = copy.deepcopy((parent.frame.__dict__, parent.phase, parent.phase_steps, parent.status))
        prompt = original + "\nTemporary check-in inspection (not a persistent arrival):\n" + json.dumps(view)
        prompt += f"\nRespond only with final: continue: child-{cid} check-in N or final: halt: child-{cid}."
        for attempt in range(6):
            step = self.request(parent, prompt, inspection=True, attempt=attempt+1)
            try:
                op, data = copy.deepcopy(parent.frame).check(step, "substitute")
                if op not in ("continue", "halt") or data["child_id"] != cid:
                    raise Refused("inspection", "decide continue or halt for the inspected child only")
                break
            except Refused as e:
                self.emit("refused", frame=parent.id, inspection=True, code=e.code, why=e.why)
                prompt += f"\nYour response was refused: {e.code}: {e.why}"
        else: raise RuntimeError("inspection-refusal-bound")
        self.emit("inspection-decision", frame=parent.id, child=cid, decision=op, check_in=data.get("check_in"))
        if op == "continue":
            child.allowance, child.used = data["check_in"], 0
            child.status = child.before_check
            if child.inbox: child.status = "runnable"
            self.enqueue(child)
            assert (parent.frame.__dict__, parent.phase, parent.phase_steps, parent.status) == durable
        else:
            self.halt(parent, child)
        # Continue retains no inspection prompt, response, declarations or extra arrival.
        self.enqueue(parent)

    def validate(self, s, op, data):
        if op == "continue": raise Refused("inspection", "continue is available only at a pending check-in")
        if op == "sleep" and not self.live_children(s) and not s.inbox:
            raise Refused("sleep", "no running child can produce another arrival")
        if op == "halt" and (data["child_id"] not in s.children or self.states[data["child_id"]].status in TERMINAL):
            raise Refused("child", "halt must name your own live child")
        if op in ("done", "failed") and self.live_children(s):
            raise Refused("children", "children are still live: wait for results or halt them before finishing")

    def publish(self, s, op, parts):
        s.sequence += 1
        value = {"child_id": f"child-{s.id}", "sequence": s.sequence, "outcome": op,
                 "status": "running" if op == "intermediate" else "completed" if op == "done" else "failed",
                 "evidence": parts[0][1], "answers": [{"goal": g, "value": a} for g, a in parts[1:]]}
        s.outputs.append(copy.deepcopy(value))
        self.emit("intermediate" if op == "intermediate" else "return", frame=s.id, kind=s.frame.kind, phase=s.phase, result=value)
        if s.parent is not None: self.deliver(self.states[s.parent], value)
        elif op != "intermediate": self.result = value
        if op != "intermediate": s.status = op

    def turn(self, s):
        self.drain(s)
        prompt = self.render(s)
        for attempt in range(6):
            step = self.request(s, prompt, attempt=attempt+1)
            try:
                candidate = copy.deepcopy(s.frame)
                op, data = candidate.check(step, s.phase)
                self.validate(s, op, data)
                s.frame = candidate
                break
            except Refused as e:
                self.emit("refused", frame=s.id, code=e.code, why=e.why)
                prompt = self.render(s) + f"\nYour step was refused: {e.code}: {e.why}\nThe step:\n{step}"
        else: raise RuntimeError("refusal-bound")
        was_phase = s.phase
        s.transitions += 1
        s.used += 1
        s.phase_steps += 1
        self.emit("transition", frame=s.id, op=op, total=s.transitions, since_check_in=s.used)
        if op == "give-up":
            self.emit("give-up", frame=s.id, kind=s.frame.kind, cause="model")
            s.phase, s.phase_steps = "assert", 0
        elif op == "delegate":
            spec = {"context": data["context"], "tools": data["tools"]}
            child = self.open(spec, s.id, data["check_in"])
            self.emit("delegate", frame=s.id, phase=s.phase, child=child.id, child_spec=spec, check_in=data["check_in"])
        elif op == "act":
            arrival = self.execute(data)
            self.emit("act", frame=s.id, phase=s.phase, argv=data, result=arrival)
            self.append_arrival(s, arrival)
        elif op in ("done", "failed", "intermediate"):
            self.publish(s, op, data)
        elif op == "sleep":
            s.status = "sleeping"
            self.emit("sleep", frame=s.id)
        elif op == "halt":
            self.halt(s, self.states[data["child_id"]])
        if op in ("delegate", "act", "intermediate", "halt"):
            s.phase = "substitute"
            if was_phase == "assert" or op == "intermediate": s.phase_steps = 0
            self.emit("resume", frame=s.id, kind=s.frame.kind, phase="substitute", cause=op)
        if s.status not in TERMINAL and s.phase == "substitute" and s.phase_steps >= 6:
            self.emit("give-up", frame=s.id, kind=s.frame.kind, cause="phase-bound")
            s.phase, s.phase_steps = "assert", 0
        self.supervise(s)
        self.enqueue(s)

    def run(self, spec):
        self.open(spec)
        try:
            while self.result is None:
                if not self.ready: raise RuntimeError("deadlock: no runnable frame or queued arrival")
                fid = self.ready.popleft()
                self.queued.discard(fid)
                s = self.states[fid]
                if s.status in TERMINAL or s.status == "check-in": continue
                if s.inspections:
                    self.inspect(s)
                elif s.status == "runnable" or s.inbox:
                    self.turn(s)
        except RuntimeError as e:
            self.result = {"outcome": "harness-error", "evidence": str(e), "answers": []}
            self.emit("stop", frame=1, result=self.result)
        return self.result


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve()
    runner = Runner(path.parent)
    try:
        result = runner.run(json.loads(path.read_text()))
        runner.emit("result", result=result)
    except InfrastructureError as e:
        runner.emit("provider-error", message=str(e))
        sys.exit(2)
