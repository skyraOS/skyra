"""Experiment 74: 72's checker, and the steps a program writes (docs/design/agentic-programs.md)."""
import json, re
from pathlib import Path
TOOLS = json.loads((Path(__file__).parent / "tools.json").read_text())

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
    def __init__(self, goal, tools, k=1):
        self.held = {1: {"context": goal, "tools": [TOOLS[t] for t in tools]}}  # received and arrived, by level
        self.tools = set(tools)
        self.kind = "act" if len(self.tools) <= k else "delegate"
        self.k = k
        if not self.tools: raise ValueError("a frame requires a tool")
        self.lines = {}  # level -> line written
        self.declared = {}  # level -> {"addr", "words", "v"}: every step's vars, kept for the final
        self.next = 2
        self.emissions = 0

    def render(self):
        out = []
        for n in sorted(set(self.held) | set(self.lines)):
            if n in self.lines:
                out.append(self.lines[n])
            elif n == 1:
                out.append("var $1: received\n" + json.dumps(self.held[1], indent=2))
            else:
                out.append(f"var ${n}: arrived\n  {json.dumps(self.held[n])}")
        out.append(f"Next free level: ${self.next}")
        return "\n".join(out)

    def check(self, step, phase, program=False):
        """`$n := ADDRESS [/ "words"]`, and in phase 2 `assert $n := VALUE`; then a final:
        `act:`, `return: done`, and `give-up` in phase 1 or `return: failed` in phase 2.
        program: the step was written by a program, whose delegation has no check-in, and
        whose evidence may be a child's evidence, never a child's answer."""
        phase2 = phase == "assert"
        raw = step.strip()
        control = re.fullmatch(r"final: (sleep|halt: child-(\d+)|continue: child-(\d+) check-in ([1-9]\d*))", raw)
        if control:
            if raw == "final: sleep": return "sleep", {}
            if control.group(2): return "halt", {"child_id": int(control.group(2))}
            return "continue", {"child_id": int(control.group(3)), "check_in": int(control.group(4))}
        check_in = None
        if "final: delegate:" in step:
            suffix = re.search(r" check-in ([1-9]\d*)\s*$", step)
            if program and suffix:
                raise Refused("check-in", "a program's delegation has no check-in: the child runs to its end")
            if not suffix and not program:
                raise Refused("check-in", "a delegation ends with check-in N, a positive transition allowance")
            if suffix:
                check_in = int(suffix.group(1))
                step = step[:suffix.start()]
        evidence_first = True  # 67, Done leads with its evidence: checked where the prompt says it
        join_return = True  # 67: a return joins as an act does, where the prompt says it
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
                           "asserted": True, "created": True, "origin": None, "tool": None, "from_tool": False, "line": line}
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
            source_n = int(ADDR.match(addr).group(1))
            source = self.declared.get(source_n)
            suffix = ADDR.match(addr).group(2)
            origin = ((source.get("origin") + suffix) if source and source.get("origin") else addr if source is None else None)
            is_goal = bool(origin and re.match(r'^\$1\.context\.goal(?=\[|\.|$)', origin)) or bool(source and source["goal"])
            decl[n] = {"addr": addr, "words": w, "v": v,
                       "goal": is_goal,
                       "arrived": source["arrived"] if source else source_n != 1,
                       "asserted": False, "created": source.get("created", False) if source else False,
                       "origin": origin if w is None else None,
                       "from_tool": source.get("from_tool", False) if source else addr.startswith("$1.tools"),
                       "tool": v["name"] if origin and re.fullmatch(r'\$1\.tools\[\d+\]', origin) and w is None and isinstance(v, dict) else None,
                       "line": f"${n} := {addr}" + (f' / "{w}"' if w is not None else "")}
            level += 1
        every = {**self.declared, **decl}
        if send == "final: give-up" and not phase2:
            op, groups = "give-up", []
        else:
            outs = "return: done|return: intermediate|return: failed" if phase2 else "return: done|return: intermediate"
            m = re.match(r'^final: (act:|delegate:|' + outs + r')((?: \$\d+(?:\+\$\d+)*)*)$', send)
            if not m:
                raise Refused("instr", "the step does not end in a final line, final: act: ..., final: return: done ... or "
                              + ("final: return: failed ..." if phase2 else "final: give-up") + f": {send}")
            op = {"delegate:": "delegate", "act:": "act", "return: done": "done", "return: intermediate": "intermediate", "return: failed": "failed"}[m.group(1)]
            groups = [[int(x[1:]) for x in g.split("+")] for g in m.group(2).split()]
        names = [n for g in groups for n in g]
        for n in names:
            if n not in every:
                raise Refused("instr", f"${n} in the final is not a var a step of this frame declared")
        if op in ("act", "delegate") and op != self.kind:
            raise Refused("kind", f"this frame may {self.kind} and return")
        unused = [n for n in decl if n not in names]
        if unused:
            raise Refused("unused", f"${unused[0]} is declared and not named in the final")
        for g in groups:
            for n in g:
                if isinstance(every[n]["v"], int):  # an exit status is sent as its text
                    every[n]["v"] = str(every[n]["v"])
                if every[n]["v"] is None and len(g) > 1:
                    raise Refused("instr", f"${n} is null, nothing, and cannot be joined")
                if op != "delegate" and every[n]["v"] is not None and not isinstance(every[n]["v"], str):
                    raise Refused("whole", f"${n} holds a record or a series, not text: substitute a part of it")
        if op == "act":
            if not groups or len(groups[0]) > 1 or every[groups[0][0]]["v"] not in self.tools:
                raise Refused("head", f"the act's head is not a tool's name")
        elif op == "delegate":
            # Syntax: goal, zero or more context values, then typed tool records.
            if not groups or len(groups[0]) != 1:
                raise Refused("goal", "delegate names one goal first")
            gd = every[groups[0][0]]
            if not isinstance(gd["v"], str) or gd.get("from_tool", False):
                raise Refused("goal", "the child goal is context text, never a tool")
            passed, context = [], []
            for group in groups[1:]:
                if len(group) != 1:
                    raise Refused("delegate", "pass each context value or tool without a join")
                d = every[group[0]]
                if d.get("tool"):
                    passed.append(d["v"]["name"])
                else:
                    context.append(d["v"])
            if not passed or len(set(passed)) >= len(self.tools) or not set(passed) <= self.tools:
                raise Refused("narrow", "pass at least one held tool type and strictly fewer types")
            child = {"context": {"goal": gd["v"], "details": context}, "tools": list(dict.fromkeys(passed)), "check_in": check_in}
        elif op in ("done", "failed", "intermediate"):
            if op == "failed" or evidence_first:  # which part is evidence is the model's judgement; it must be in the frame
                if not groups or len(groups[0]) > 1:
                    raise Refused("evidence", f"{op} does not name first what in the frame shows it")
                evidence, groups = every[groups[0][0]], groups[1:]
                if evidence.get("created", evidence["asserted"]):
                    raise Refused("evidence", "the evidence is an assertion, not a part of the frame")
                src = re.match(r"^\$(\d+)\.answers(?=\[|\.|$)", evidence["addr"] or "")
                if program and src and isinstance(self.held.get(int(src[1])), dict) and "child_id" in self.held[int(src[1])]:
                    raise Refused("evidence", "a child's answer is not evidence: cite the child's evidence")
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
                        if not (every[n]["arrived"] or every[n].get("created", False)):
                            raise Refused("item", f"${n} is not a part of what arrived" + (" or an assertion" if phase2 else ""))
        for n in sorted(decl):
            self.lines[n] = decl[n]["line"]
            self.held[n] = decl[n]["v"]
        if op != "give-up":  # a phase 2 frame holds phase 1's lines, without its give-up
            self.emissions += 1
            self.lines[level - 0.5 + self.emissions * 0.000001] = raw.splitlines()[-1]
        self.declared.update(decl)
        self.next = level
        join = lambda g: "/".join(str(every[n]["v"]).strip("/") if i else str(every[n]["v"]).rstrip("/")
                                  for i, n in enumerate(g))
        if op == "delegate":
            return op, child
        if op == "act":
            return op, [None if every[g[0]]["v"] is None else join(g) for g in groups]
        head = [("evidence " + (evidence["addr"] or ""), evidence["v"])] if evidence else []
        if op == "failed":
            return op, head + [("goal", every[groups[0][0]]["v"])]
        return op, head + [(every[g[0]]["v"], join(a)) for g, a in zip(groups[0::2], groups[1::2])]

