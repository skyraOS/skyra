"""Experiment 67: substitution first, and assertion after a give-up.

A frame receives one value, $1: the goal, then each tool with its man page's
description (tools.json). Claude writes a step: vars, each a part of what
was received or arrived, and a final that acts, returns done, or gives up.
The checker refuses it by 67's rules or runs it; what ran arrives as the
next var. At PHASE=2 a give-up opens a phase 2 frame: what phase 1 held,
its give-up left out, under a prompt that adds assert and ends done or
failed. Usage: PHASE=2 PROMPT=phase-1-join python3 -I step.py CASE.json
"""
import hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PHASE = int(os.environ.get("PHASE", "1"))
PROMPT = os.environ.get("PROMPT", f"phase-{PHASE}")  # a variant of the phase's prompt, by its file in prompts/
SYSTEM = open(os.path.join(HERE, "prompts", f"{PROMPT}.txt")).read().rstrip("\n")
PROMPT2 = os.environ.get("PROMPT2", "phase-2")
SYSTEM2 = open(os.path.join(HERE, "prompts", f"{PROMPT2}.txt")).read().rstrip("\n")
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
                out.append("var $1: received\n  [1]: " + json.dumps(goal))
                for i, t in enumerate(tools, 2):
                    out.append(f"  [{i}]: tool\n    .name: {t['name']}\n    .about: {t['about']}\n"
                               f"    .usage: {t['usage']}\n    .flags:\n" +
                               "\n".join(f"      [{j}]: {f}" for j, f in enumerate(t["flags"], 1)))
            else:
                out.append(f"var ${n}: arrived\n  {json.dumps(self.held[n])}")
        out.append(f"Next free level: ${self.next}")
        return "\n".join(out)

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


def ask(system, prompt):
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    args = ["claude", "-p", "--output-format", "json", "--model", "claude-opus-5-5", "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "user", "--settings", '{"disableAllHooks":true}',
            "--system-prompt", system, "--effort", "high", "--", prompt]
    p = subprocess.run(args, capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise SystemExit(f"claude CLI exit {p.returncode}: {p.stderr.strip()} {p.stdout.strip()[:500]}")
    out = json.loads(p.stdout)
    if out.get("stop_reason") == "refusal":
        raise SystemExit("declined: stop_reason refusal")
    res = out["result"].strip()
    try:  # the first JSON object in the reply; a reply may hold more than one
        return json.JSONDecoder().raw_decode(res[res.find("{"):])[0]["step"]
    except (ValueError, KeyError, TypeError):
        raise SystemExit(f"unparsed reply: {res[:500]!r}")


def frame(f, system, name, cwd):
    """Steps of one phase, up to the bound. Returns how it ended: done, failed, give-up, or None if it stopped."""
    print(f"--- prompt: phase {2 if system is SYSTEM2 else 1}, {name}, sha256 {hashlib.sha256(system.encode()).hexdigest()[:12]}")
    for _ in range(STEPS):
        prompt = f.render()
        for attempt in range(3):
            step = ask(system, prompt)
            print(f"--- ask (level ${f.next}), attempt {attempt + 1}\n{step}")
            try:
                op, parts = f.check(step, system)
                break
            except Refused as r:
                print(f"REFUSED {r.code}: {r.why}")
                prompt = f.render() + f"\n\nYour step was refused: {r.code}: {r.why}\nThe step:\n{step}"
        else:
            print("=== refused three times")
            return None
        if op == "give-up":
            print("=== give-up by model")
            return op
        if op in ("done", "failed"):
            print(f"=== return {op}" + "".join(f"; {g!r}: {v!r}" for g, v in parts))
            return op
        argv = [v for v in parts if v is not None]  # null is nothing: no argument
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
    if system is SYSTEM2:
        print(f"=== failed by bound, {STEPS} steps")
        return "failed"
    print(f"=== give-up by bound, {STEPS} steps")
    return "give-up"


def run(goal, tools, cwd):
    f = Frame(goal, tools)
    if frame(f, SYSTEM, PROMPT, cwd) == "give-up" and PHASE >= 2:
        # the system's transition: a new frame holding what phase 1 held, its give-up left out (67, The phase 2 frame)
        print("--- open phase 2")
        frame(f, SYSTEM2, PROMPT2, cwd)


if __name__ == "__main__":
    if sys.argv[1] == "--prompt":
        sys.exit(print(SYSTEM))
    goal, tools = json.load(open(sys.argv[1]))
    # relative paths land beside the case, inside the test directory
    run(goal, tools, os.path.dirname(os.path.abspath(sys.argv[1])))
