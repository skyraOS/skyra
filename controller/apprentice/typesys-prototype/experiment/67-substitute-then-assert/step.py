"""Experiment 67, phase 1: can the model reach a goal by substitution alone?

A frame receives one value, $1: the goal, then each tool with its man page's
description (tools.json). Claude writes a step: vars, each a part of what
was received or arrived, and a final that acts, returns done, or gives up.
The checker refuses it by 67's rules or runs it; what ran arrives as the
next var. Phase 2 is not built. Usage: PHASE=1 python3 -I step.py CASE.json
"""
import hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PHASE = int(os.environ.get("PHASE", "1"))
PROMPT = os.environ.get("PROMPT", f"phase-{PHASE}")  # a variant of the phase's prompt, by its file in prompts/
SYSTEM = open(os.path.join(HERE, "prompts", f"{PROMPT}.txt")).read().rstrip("\n")
TOOLS = json.load(open(os.path.join(HERE, "tools.json")))
EXIT_FIRST = "done $e" in SYSTEM  # proposal 67, Done leads with the exit status: checked where the prompt says it
STEPS = 6  # the step bound: past it, the system gives up for the frame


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

    def check(self, step):
        """Phase 1: `$n := ADDRESS [/ "words"]`, then `final: act:`, `final: return: done`, or `final: give-up`."""
        lines = [l.strip() for l in step.strip().split("\n") if l.strip()]
        if not lines:
            raise Refused("instr", "the step is empty")
        *body, send = lines
        level, decl = self.next, {}
        for line in body:
            m = re.match(r'^\$(\d+) := (\S+)(?: / "(.*)")?$', line)
            if not m:
                if re.match(r'^(cut|sub|assert) ', line):
                    raise Refused("instr", f"not a line of a step: {line}: a line is $n := ADDRESS or $n := ADDRESS / \"words\"")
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
                       "arrived": int(ADDR.match(addr).group(1)) != 1}
            level += 1
        every = {**self.declared, **decl}
        if send == "final: give-up":
            op, groups = "give-up", []
        else:
            m = re.match(r'^final: (act:|return: done)((?: \$\d+(?:\+\$\d+)*)*)$', send)
            if not m:
                raise Refused("instr", f"the step does not end in a final line, final: act: ..., final: return: done ... or final: give-up: {send}")
            op = "act" if m.group(1) == "act:" else "done"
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
                if not isinstance(every[n]["v"], str):
                    raise Refused("whole", f"${n} holds a record or a series, not text: substitute a part of it")
        if op == "act":
            if len(groups[0]) > 1 or every[groups[0][0]]["v"] not in self.tools:
                raise Refused("head", f"the act's head is not a tool's name")
        elif op == "done":
            if EXIT_FIRST:
                e = groups[0][0] if groups and len(groups[0]) == 1 else None
                if e is None or not re.match(r'^\$\d+\.exit$', every[e]["addr"]) or not every[e]["arrived"]:
                    raise Refused("evidence", "done does not name first the exit status of what arrived")
                if every[e]["v"] != "0":
                    raise Refused("evidence", f"${e}, the exit status done names, is {every[e]['v']}, not 0")
                groups = groups[1:]
            if len(groups) % 2 or any(len(g) > 1 for g in groups):
                raise Refused("item", "a return's answers are pairs of vars, with no join")
            for g, a in zip(groups[0::2], groups[1::2]):
                if not every[g[0]]["goal"]:
                    raise Refused("item", f"${g[0]} is not a part of the goal")
                if not every[a[0]]["arrived"]:
                    raise Refused("item", f"${a[0]} is not a part of what arrived")
        for n in sorted(decl):
            d = decl[n]
            self.lines[n] = f"${n} := {d['addr']}" + (f' / "{d["words"]}"' if d["words"] is not None else "")
        self.lines[level - 0.5] = send
        self.declared.update(decl)
        self.next = level
        join = lambda g: "/".join(str(every[n]["v"]).strip("/") if i else str(every[n]["v"]).rstrip("/")
                                  for i, n in enumerate(g))
        if op == "act":
            return op, [join(g) for g in groups]
        return op, ([("exit", "0")] if EXIT_FIRST else []) + [
            (every[g[0]]["v"], every[a[0]]["v"]) for g, a in zip(groups[0::2], groups[1::2])]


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


def run(goal, tools, cwd):
    f = Frame(goal, tools)
    print(f"--- prompt: phase {PHASE}, {PROMPT}, sha256 {hashlib.sha256(SYSTEM.encode()).hexdigest()[:12]}")
    for _ in range(STEPS):
        prompt = f.render()
        for attempt in range(3):
            step = ask(SYSTEM, prompt)
            print(f"--- ask (level ${f.next}), attempt {attempt + 1}\n{step}")
            try:
                op, parts = f.check(step)
                break
            except Refused as r:
                print(f"REFUSED {r.code}: {r.why}")
                prompt = f.render() + f"\n\nYour step was refused: {r.code}: {r.why}\nThe step:\n{step}"
        else:
            print("=== refused three times")
            return
        if op == "give-up":
            print("=== give-up by model")
            return
        if op == "done":
            print("=== return done" + "".join(f"; {g!r}: {v!r}" for g, v in parts))
            return
        if any("/" in v and not v.startswith(HERE) for v in parts):
            print(f"BLOCKED {parts}: a path outside the test directory")
            return
        try:
            p = subprocess.run(parts, capture_output=True, text=True, cwd=cwd, stdin=subprocess.DEVNULL)
            arrival = {"exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
        except OSError as e:  # a head that cannot be run arrives as a failure
            arrival = {"exit": 127 if isinstance(e, FileNotFoundError) else 126, "stdout": "", "stderr": str(e)}
        print(f"=== ran {parts} -> {json.dumps(arrival)}")
        f.held[f.next] = arrival
        f.next += 1
    print(f"=== give-up by bound, {STEPS} steps")


if __name__ == "__main__":
    if sys.argv[1] == "--prompt":
        sys.exit(print(SYSTEM))
    goal, tools = json.load(open(sys.argv[1]))
    # relative paths land beside the case, inside the test directory
    run(goal, tools, os.path.dirname(os.path.abspath(sys.argv[1])))
