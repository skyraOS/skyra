"""Print a run ask by ask: exactly what each ask sent the model, and its reply.

Each line sent is marked against the ask before it: '+' new, '-' gone (sent
before, not now), unchanged runs folded. A fresh run resends the whole frame,
so most lines repeat and its last line is rewritten; a resumed run sends only
what the frame gained, and the session holds the rest.

  python3 -I show_turns.py data/<round>/<prompt>/<case>-0.turns.jsonl   a run with TURNS recorded
  python3 -I show_turns.py --claude ID [ID ...]                          claude CLI sessions, in order
  python3 -I show_turns.py --codex ID                                    a kept Codex session
"""
import difflib, glob, json, os, re, sys

WIDTH = 110


def from_turns(path):
    return [(t["sent"], t["reply"], t.get("session")) for t in map(json.loads, open(path))]


def text(content):
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content if isinstance(b, dict))


def from_claude(ids):
    out = []
    for i in ids:
        f, = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{i}*.jsonl"))
        sent = None
        for e in map(json.loads, open(f)):
            if e.get("type") == "user":
                sent = text(e["message"]["content"])
            elif e.get("type") == "assistant" and sent is not None:
                r = text(e["message"]["content"])
                if r:
                    out.append((sent, r, os.path.basename(f)[:8]))
                    sent = None
    return out


def from_codex(i):
    f, = glob.glob(os.path.expanduser(f"~/.codex/sessions/**/*{i}*.jsonl"), recursive=True)
    out, sent = [], None
    for e in map(json.loads, open(f)):
        p = e.get("payload", {})
        if e.get("type") == "response_item" and p.get("type") == "message":
            t = "".join(c.get("text", "") for c in p.get("content", []))
            if p["role"] == "user":
                sent = t
            elif p["role"] == "assistant" and sent is not None:
                out.append((sent, t, i[:8]))
                sent = None
    return out


FLAG = re.compile(r"^ {6}\[\d+\]: -")  # a tool's flag, in $1: folded, the descriptions are long and fixed


def fold(lines):
    out, n = [], 0
    for l in lines + [None]:
        if l is not None and FLAG.match(l[4:] if l[:4] in ("  + ", "  - ") else l):
            n += 1
            continue
        if n:
            out.append(f"      ... {n} flag lines ...")
            n = 0
        if l is not None:
            out.append(l)
    return out


def clip(line):
    return line if len(line) <= WIDTH else line[:WIDTH - 3] + "..."


def show(turns):
    before, last = [], None
    for n, (sent, reply, session) in enumerate(turns, 1):
        lines = sent.split("\n")
        resumed = session is not None and session == last  # the session holds every ask before, and its reply
        print(f"\n=== ask {n}: sent {len(sent):,} characters, {len(lines)} lines" + (f" (session {session})" if session else "")
              + (f"\n      appended to the session, which already holds asks 1-{n - 1} and their replies" if resumed else ""))
        same, shown = 0, []
        for op in (("+ " + l for l in lines) if resumed else difflib.ndiff(before, lines)):
            if op.startswith("? "):
                continue
            if op.startswith("  "):
                same += 1
                continue
            if same:
                shown.append(f"      ... {same} lines as the ask before ...")
                same = 0
            shown.append(("  + " if op[0] == "+" else "  - ") + op[2:])
        if same:
            shown.append(f"      ... {same} lines as the ask before ...")
        for l in fold(shown):
            print(clip(l))
        print("  reply: " + clip(reply.replace("\n", "\\n")))
        before, last = lines, session
    print("\ncharacters sent per ask: " + ", ".join(f"{len(s):,}" for s, _, _ in turns)
          + f"; total {sum(len(s) for s, _, _ in turns):,}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    show(from_claude(a[1:]) if a[0] == "--claude" else from_codex(a[1]) if a[0] == "--codex" else from_turns(a[0]))
