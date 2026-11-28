"""Experiment 73: act programs, on 67's driver.

67's step.py, phase 1, with one addition: where the prompt holds the
library ({LIBRARY}, filled from skyra-act -doc for the frame's tools), a
reply may be {"program": ...} in place of {"step": ...}. skyra-act runs the
program and asks for each tool call as a step; this driver checks that step
with 67's checker, runs it, and answers with what arrived. The checker,
path guard and act runner are 67's. Usage: PROMPT=program python3 -I step.py CASE.json
"""
import hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPT = os.environ.get("PROMPT", "lines")  # a variant of the phase's prompt, by its file in prompts/
SYSTEM = open(os.path.join(HERE, "prompts", f"{PROMPT}.txt")).read().rstrip("\n")
SYSTEM2 = None  # 73 has no phase 2
ACT = os.path.join(HERE, "skyra-act")  # built by setup.sh from cmd/skyra-act
PROVIDER = os.environ.get("PROVIDER", "claude")
RESUME = os.environ.get("RESUME") == "1"  # one provider session per frame (Session, below)
if PROVIDER == "codex":
    import runpy
    _codex = runpy.run_path(os.path.join(HERE, "codex_provider.py"))
    complete, CodexSession = _codex["complete"], _codex["Session"]
PROGRAMS = "{LIBRARY}" in SYSTEM
APPEND = "(next free level $" in SYSTEM  # the -append prompts: the frame renders append-only (Frame.level)  # a reply may be a program where the prompt teaches the library
TOOLS = json.load(open(os.path.join(HERE, "tools.json")))
STEPS = 6  # the step bound: past it, the system gives up for a phase 1 frame, and fails a phase 2 frame


class Refused(Exception):
    def __init__(self, code, why):
        super().__init__(f"{code}: {why}")
        self.code, self.why = code, why


def text(v):
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return "\n".join(map(str, v))
    if isinstance(v, dict):
        return "\n".join(f"{k}: {text(x)}" for k, x in v.items())
    return str(v)


ADDR = re.compile(r'^\$(\d+)((?:\.[A-Za-z_]+|\[\d+(?::\d+)?\])*)$')


def resolve(frame, addr):
    m = ADDR.match(addr)
    if not m:
        raise Refused("instr", f"{addr} is not an address")
    n = int(m.group(1))
    if n not in frame.held:
        if n in frame.declared:
            raise Refused("unstored", f"${n} is a line of a step: substitute only from what you received and what arrived")
        raise Refused("unstored", f"${n} is not a var this frame received or that arrived")
    v = frame.held[n]
    for sel in re.findall(r'\.[A-Za-z_]+|\[\d+(?::\d+)?\]', m.group(2)):
        if sel.startswith("."):
            if not isinstance(v, dict) or sel[1:] not in v:
                raise Refused("unread", f"{sel} does not apply to {addr}")
            v = v[sel[1:]]
        else:
            a, _, b = sel[1:-1].partition(":")
            i, j = int(a), int(b or a)
            items = v if isinstance(v, list) else text(v).split("\n")
            if isinstance(v, str) and items and items[-1] == "":
                items = items[:-1]
            if not (1 <= i <= j <= len(items)):
                raise Refused("unread", f"{sel} is outside {addr}")
            part = items[i - 1:j]
            v = part[0] if len(part) == 1 else (part if isinstance(v, list) else "\n".join(part))
    return v


def words_in(s, w):
    return re.search(r'(?<![A-Za-z0-9])' + re.escape(w) + r'(?![A-Za-z0-9])', s) is not None


class Frame:
    def __init__(self, goal, tools):
        self.held = {1: [goal, *(TOOLS[t] for t in tools)]}  # received and arrived, by level
        self.tools = set(tools)
        self.lines = {}  # level -> line written
        self.declared = {}  # level -> {"addr", "words", "v"}: every step's vars, kept for the final
        self.next = 2

    def render(self):
        out = []
        for n in sorted(set(self.held) | set(self.lines)):
            if n in self.lines:
                out.append(self.lines[n])
            elif n == 1:
                goal, *tools = self.held[1]
                out.append(f"var $1: received{self.level(1)}\n  [1]: " + json.dumps(goal))
                for i, t in enumerate(tools, 2):
                    out.append(f"  [{i}]: tool\n    .name: {t['name']}\n    .about: {t['about']}\n"
                               f"    .usage: {t['usage']}\n    .flags:\n" +
                               "\n".join(f"      [{j}]: {f}" for j, f in enumerate(t["flags"], 1)))
            else:
                out.append(f"var ${n}: arrived{self.level(n)}\n  {json.dumps(self.held[n])}")
        if not APPEND:
            out.append(f"Next free level: ${self.next}")
        return "\n".join(out)

    def refused(self, what, text):
        """APPEND: a refused step or program stays in the frame where it was refused, after the last var,
        before the next step's lines, so fresh and resumed asks both see it from then on."""
        key = self.next - 0.75 + 0.01 * sum(1 for k in self.lines if self.next - 1 < k < self.next - 0.5)
        self.lines[key] = f"refused {what}: " + "\n".join("  " + l if i else l for i, l in enumerate(text.split("\n")))

    def level(self, n):
        """APPEND: each var's first line carries the next free level after it, so no line is ever rewritten.
        At an ask the last held var is the frame's last level, so the last var's is the current one."""
        if not APPEND:
            return ""
        assert n != max(self.held) or self.next == n + 1, (n, self.next)
        return f" (next free level ${n + 1})"

    def check(self, step, system):
        """`$n := ADDRESS [/ "words"]`, and in phase 2 `assert $n := VALUE`; then a final:
        `act:`, `return: done`, and `give-up` in phase 1 or `return: failed` in phase 2."""
        phase2 = system is SYSTEM2
        evidence_first = "done $e" in system  # 67, Done leads with its evidence: checked where the prompt says it
        join_return = "one answer" in system  # 67: a return joins as an act does, where the prompt says it
        lines = [l.strip() for l in step.strip().split("\n") if l.strip()]
        if not lines:
            raise Refused("instr", "the step is empty")
        *body, send = lines
        level, decl, evidence = self.next, {}, None
        for line in body:
            m = re.match(r"^assert \$(\d+) := ('[^']*'|null)$", line) if phase2 else None
            if m:
                n, val = int(m.group(1)), m.group(2)
                if n != level:
                    raise Refused("instr", f"${n} is not the next free level, ${level}")
                lit = None if val == "null" else val[1:-1]
                if lit and len(lit) > 2 and any(words_in(text(v), lit) for v in self.held.values()):
                    raise Refused("copies", f"'{lit}' is text a var holds: substitute it instead")
                decl[n] = {"addr": None, "words": None, "v": lit, "goal": False, "arrived": False,
                           "asserted": True, "line": line}
                level += 1
                continue
            m = re.match(r'^\$(\d+) := (\S+)(?: / "(.*)")?$', line)
            if not m:
                if re.match(r'^(cut|sub|assert) ', line):
                    raise Refused("instr", f"not a line of a step: {line}: a line is $n := ADDRESS or $n := ADDRESS / \"words\""
                                  + (", or assert $n := VALUE" if phase2 else ""))
                raise Refused("instr", f"not a line of a step: {line}")
            n, addr, w = int(m.group(1)), m.group(2), m.group(3)
            if n != level:
                raise Refused("instr", f"${n} is not the next free level, ${level}")
            v = resolve(self, addr)
            if w is not None:
                if not words_in(text(v), w):
                    raise Refused("unread", f'"{w}" is not a run of words in {addr}')
                v = w
            if (addr, w) in [(d["addr"], d["words"]) for d in decl.values()]:
                raise Refused("repeated", f"{addr}{' / ' + repr(w) if w else ''} is substituted twice")
            decl[n] = {"addr": addr, "words": w, "v": v,
                       "goal": re.match(r'^\$1\[1\](?=\[|\.|$)', addr) is not None,
                       "arrived": int(ADDR.match(addr).group(1)) != 1, "asserted": False,
                       "line": f"${n} := {addr}" + (f' / "{w}"' if w is not None else "")}
            level += 1
        every = {**self.declared, **decl}
        if send == "final: give-up" and not phase2:
            op, groups = "give-up", []
        else:
            outs = "return: done|return: failed" if phase2 else "return: done"
            m = re.match(r'^final: (act:|' + outs + r')((?: \$\d+(?:\+\$\d+)*)*)$', send)
            if not m:
                raise Refused("instr", "the step does not end in a final line, final: act: ..., final: return: done ... or "
                              + ("final: return: failed ..." if phase2 else "final: give-up") + f": {send}")
            op = {"act:": "act", "return: done": "done", "return: failed": "failed"}[m.group(1)]
            groups = [[int(x[1:]) for x in g.split("+")] for g in m.group(2).split()]
        names = [n for g in groups for n in g]
        for n in names:
            if n not in every:
                raise Refused("instr", f"${n} in the final is not a var a step of this frame declared")
        unused = [n for n in decl if n not in names]
        if unused:
            raise Refused("unused", f"${unused[0]} is declared and not named in the final")
        for g in groups:
            for n in g:
                if isinstance(every[n]["v"], int):  # an exit status is sent as its text
                    every[n]["v"] = str(every[n]["v"])
                if every[n]["v"] is None and len(g) > 1:
                    raise Refused("instr", f"${n} is null, nothing, and cannot be joined")
                if every[n]["v"] is not None and not isinstance(every[n]["v"], str):
                    raise Refused("whole", f"${n} holds a record or a series, not text: substitute a part of it")
        if op == "act":
            if len(groups[0]) > 1 or every[groups[0][0]]["v"] not in self.tools:
                raise Refused("head", f"the act's head is not a tool's name")
        elif op in ("done", "failed"):
            if op == "failed" or evidence_first:  # which part is evidence is the model's judgement; it must be in the frame
                if not groups or len(groups[0]) > 1:
                    raise Refused("evidence", f"{op} does not name first what in the frame shows it")
                evidence, groups = every[groups[0][0]], groups[1:]
                if evidence["asserted"]:
                    raise Refused("evidence", "the evidence is an assertion, not a part of the frame")
            if op == "failed":
                if len(groups) != 1 or len(groups[0]) > 1 or not every[groups[0][0]]["goal"]:
                    raise Refused("item", "failed names its evidence, then one part of the goal it contradicts")
            else:
                if len(groups) % 2 or any(len(g) > 1 for g in groups[0::2]):
                    raise Refused("item", "a return's answers are pairs of vars" + ("" if join_return else ", with no join"))
                if not join_return and any(len(g) > 1 for g in groups):
                    raise Refused("item", "a return's answers are pairs of vars, with no join")
                for g, a in zip(groups[0::2], groups[1::2]):
                    if not every[g[0]]["goal"]:
                        raise Refused("item", f"${g[0]} is not a part of the goal")
                    for n in a:
                        if not (every[n]["arrived"] or (phase2 and every[n]["asserted"])):
                            raise Refused("item", f"${n} is not a part of what arrived" + (" or an assertion" if phase2 else ""))
        for n in sorted(decl):
            self.lines[n] = decl[n]["line"]
        if op != "give-up":  # a phase 2 frame holds phase 1's lines, without its give-up
            self.lines[level - 0.5] = send
        self.declared.update(decl)
        self.next = level
        join = lambda g: "/".join(str(every[n]["v"]).strip("/") if i else str(every[n]["v"]).rstrip("/")
                                  for i, n in enumerate(g))
        if op == "act":
            return op, [None if every[g[0]]["v"] is None else join(g) for g in groups]
        head = [("evidence " + (evidence["addr"] or ""), evidence["v"])] if evidence else []
        if op == "failed":
            return op, head + [("goal", every[groups[0][0]]["v"])]
        return op, head + [(every[g[0]]["v"], join(a)) for g, a in zip(groups[0::2], groups[1::2])]


def ask(system, frame, note=""):
    """frame is the rendered frame; note, a refusal of the last attempt, sent after it."""
    sent = turn(frame, note) if RESUME else frame + note  # resumed: only what the frame gained
    resumed = SESSION.id
    if PROVIDER == "codex" and RESUME:  # the session's thread stands for SESSION.id
        global CODEX
        if SESSION.id is None:  # a new session: the first, or a restart
            if CODEX:
                CODEX.close()
            CODEX = CodexSession()
        res = complete(system, sent, CODEX).strip()
        SESSION.id = CODEX.thread
    elif PROVIDER == "codex":  # 72's tool-free Codex transport; MODEL picks from its verified catalog
        res = complete(system, sent).strip()
    else:
        res = claude(system, sent)
    if os.environ.get("TURNS"):  # what each ask sent and got, exactly, one JSON line per ask (show_turns.py)
        with open(os.environ["TURNS"], "a") as t:
            t.write(json.dumps({"provider": PROVIDER, "model": os.environ.get("MODEL", "") if PROVIDER == "codex"
                                else "claude-opus-5-5", "resume": RESUME, "resumed": resumed, "session": SESSION.id,
                                "sent": sent, "reply": res}) + "\n")
    try:  # the first JSON object in the reply; a reply may hold more than one
        reply = json.JSONDecoder().raw_decode(res[res.find("{"):])[0]
        if "program" in reply and PROGRAMS:
            return {"program": reply["program"]}
        return {"step": reply["step"]}
    except (ValueError, KeyError, TypeError):
        raise SystemExit(f"unparsed reply: {res[:500]!r}")


class Session:
    """RESUME=1: one provider session per frame (a claude CLI session, or a Codex thread), so each ask after the first reads the conversation
    so far from the prompt cache and sends only what the frame gained (72's README, Token cost).
    The model then sees its earlier replies, and old Next free level lines stay: a different condition."""
    id = None
    body = ""  # the frame as last sent, without its Next free level line


SESSION = Session()
CODEX = None  # with PROVIDER=codex and RESUME=1, the frame's Codex session


def turn(frame, note=""):
    """What this ask sends: the whole frame to start a session, then only what the frame gained.
    Without APPEND the frame's last line, Next free level, is rewritten, so it is sent again each turn."""
    body, tail = (frame, "") if APPEND else frame.rsplit("\n", 1)
    if SESSION.id and body.startswith(SESSION.body):
        new = body[len(SESSION.body):].strip("\n")
        text = "\n".join((["The frame continues:\n" + new] if new else []) + ([tail] if tail else [])) + note
    else:
        if SESSION.id:
            print("--- session restarted: the frame is not an extension of what was sent")
        SESSION.id, text = None, frame + note
    SESSION.body = body
    return text.lstrip("\n")


def claude(system, prompt):
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    resume = RESUME
    args = ["claude", "-p", "--output-format", "json", "--model", "claude-opus-5-5", "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "user", "--settings", '{"disableAllHooks":true}',
            "--system-prompt", system, "--effort", "high"] + (["--resume", SESSION.id] if resume and SESSION.id else [])
    # the prompt on stdin, not as an argument: a frame can be long; cwd fixed, as resume finds a session by it
    p = subprocess.run(args, capture_output=True, text=True, env=env, input=prompt, cwd=HERE)
    if p.returncode != 0:
        raise SystemExit(f"claude CLI exit {p.returncode}: {p.stderr.strip()} {p.stdout.strip()[:500]}")
    out = json.loads(p.stdout)
    if out.get("stop_reason") == "refusal":
        raise SystemExit("declined: stop_reason refusal")
    u = out.get("usage", {})
    if resume:
        SESSION.id = out["session_id"]
    print(f"--- usage: cache read {u.get('cache_read_input_tokens', 0)}, cache write {u.get('cache_creation_input_tokens', 0)}, "
          f"input {u.get('input_tokens', 0)}, output {u.get('output_tokens', 0)}" + (f", session {out['session_id']}" if resume else ""))
    return out["result"].strip()


def act(f, argv, cwd):
    """67's act: the path guard, then argv run; what ran arrives as the next var. None if blocked."""
    if any("/" in v and not v.startswith(HERE) for v in argv):
        print(f"BLOCKED {argv}: a path outside the test directory")
        return None
    try:
        p = subprocess.run(argv, capture_output=True, text=True, cwd=cwd, stdin=subprocess.DEVNULL)
        arrival = {"exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
    except OSError as e:  # a head that cannot be run arrives as a failure
        arrival = {"exit": 127 if isinstance(e, FileNotFoundError) else 126, "stdout": "", "stderr": str(e)}
    print(f"=== ran {argv} -> {json.dumps(arrival)}")
    f.held[f.next] = arrival
    f.next += 1
    return arrival


def request(f, src=""):
    """The frame as skyra-act reads it: held vars, the next level, each tool by its name's address in $1."""
    tools = {t["name"]: f"$1[{i}].name" for i, t in enumerate(f.held[1][1:], 2)}
    return {"held": {str(n): v for n, v in f.held.items()}, "next": f.next, "tools": tools, "program": src}


def library(f):
    p = subprocess.run([ACT, "-doc"], input=json.dumps(request(f)), capture_output=True, text=True, check=True)
    return p.stdout


def program(f, system, src, cwd):
    """Runs src under skyra-act. Each act it asks for is checked here as a step, by 67's checker, and run.
    Returns the final's (op, parts), ("continue", None) if it handed the next step back, or None if blocked;
    raises Refused if the program was refused. The acts before a refusal stand."""
    p = subprocess.Popen([ACT], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    send = lambda m: (p.stdin.write(json.dumps(m) + "\n"), p.stdin.flush())
    send(request(f, src))
    end = None
    for line in p.stdout:
        m = json.loads(line)
        if "end" in m:
            end = m["end"]
            break
        step = m["act"]["step"]
        print(f"--- program step (level ${f.next})\n{step}")
        try:
            op, parts = f.check(step, system)
        except Refused as r:
            print(f"REFUSED {r.code}: {r.why}")
            send({"refused": {"code": r.code, "why": r.why}})
            continue
        argv = [v for v in parts if v is not None]
        if op != "act" or argv != m["act"]["argv"]:  # the checker's own reading of the step must be what skyra-act asked
            p.kill()
            raise SystemExit(f"skyra-act asked {m['act']['argv']}, the checker read {op} {argv}")
        arrival = act(f, argv, cwd)
        if arrival is None:
            p.kill()
            return None
        send({"arrival": arrival})
    p.stdin.close()
    p.stdout.close()
    p.wait()
    if end is None:
        raise SystemExit(f"skyra-act exit {p.returncode} without an end")
    print(f"--- program end: {end['kind']}, {end['calls']} calls, {end['version']}, program sha256 {end['program_sha256'][:12]}")
    if end["kind"] == "refused":
        raise Refused(end["code"], f"line {end['line']} of the program: {end['why']}")
    if end["kind"] == "continue":
        return "continue", None
    print(f"--- program final\n{end['final']}")
    return f.check(end["final"], system)  # done or give-up, checked as any step


def frame(f, system, name, cwd):
    """Steps of the frame, up to the bound. Returns how it ended: done, give-up, or None if it stopped."""
    print(f"--- resume: {RESUME}")
    print(f"--- provider: {PROVIDER}" + (f", model {os.environ.get('MODEL', 'gpt-6.1-sol')}" if PROVIDER == "codex" else ""))
    print(f"--- prompt: {name}, sha256 {hashlib.sha256(system.encode()).hexdigest()[:12]}")
    for _ in range(STEPS):
        note = ""
        for attempt in range(3):
            reply = ask(system, f.render(), note)
            try:
                if "program" in reply:
                    src = reply["program"]
                    print(f"--- ask (level ${f.next}), attempt {attempt + 1}, program\n{src}")
                    res = program(f, system, src, cwd)
                else:
                    step = reply["step"]
                    print(f"--- ask (level ${f.next}), attempt {attempt + 1}\n{step}")
                    res = f.check(step, system)
                break
            except Refused as r:
                print(f"REFUSED {r.code}: {r.why}")
                if APPEND:  # the refusal becomes part of the frame, in either mode
                    body = src if "program" in reply else step
                    f.refused("program" if "program" in reply else "step", f"{r.code}: {r.why}\n" + body)
                    continue
                what = f"program was refused: {r.code}: {r.why}\nThe program:\n{src}" if "program" in reply \
                    else f"step was refused: {r.code}: {r.why}\nThe step:\n{step}"
                note = f"\n\nYour {what}"
        else:
            print("=== refused three times")
            return None
        if res is None:
            return None
        op, parts = res
        if op == "continue":
            continue
        if op == "give-up":
            print("=== give-up by model")
            return op
        if op == "done":
            print(f"=== return {op}" + "".join(f"; {g!r}: {v!r}" for g, v in parts))
            return op
        if act(f, [v for v in parts if v is not None], cwd) is None:  # null is nothing: no argument
            return None
    print(f"=== give-up by bound, {STEPS} steps")
    return "give-up"


def run(goal, tools, cwd):
    global CODEX
    SESSION.id, SESSION.body = None, ""  # a frame is one session
    f = Frame(goal, tools)
    system = SYSTEM.replace("{LIBRARY}", library(f)) if PROGRAMS else SYSTEM
    try:
        frame(f, system, PROMPT, cwd)
    finally:
        if CODEX:
            CODEX.close()
            CODEX = None


if __name__ == "__main__":
    if sys.argv[1] == "--prompt":
        sys.exit(print(SYSTEM))
    goal, tools = json.load(open(sys.argv[1]))
    # relative paths land beside the case, inside the test directory
    run(goal, tools, os.path.dirname(os.path.abspath(sys.argv[1])))
