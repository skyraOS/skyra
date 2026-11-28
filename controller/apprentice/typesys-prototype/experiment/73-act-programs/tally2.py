"""Round 2: fresh against resumed, per condition: tokens from each ask's usage line, and how steps name vars.
Usage: python3 -I tally2.py data/2-opus-fresh data/2-opus-resume ..."""
import glob, json, re, sys


def usage(line):
    if line.startswith("--- usage: {"):  # Codex: input includes cached
        u = json.loads(line[len("--- usage: "):])
        return u.get("cached_input_tokens", 0), 0, u.get("input_tokens", 0) - u.get("cached_input_tokens", 0), u.get("output_tokens", 0)
    m = re.match(r"--- usage: cache read (\d+), cache write (\d+), input (\d+), output (\d+)", line)
    return tuple(map(int, m.groups())) if m else None


for d in sys.argv[1:]:
    tot, runs, acts, reuse = [0, 0, 0, 0], 0, 0, 0
    for f in sorted(glob.glob(f"{d}/*/*-[0-9].txt")):
        runs += 1
        log = open(f).read()
        for l in log.splitlines():
            u = usage(l)
            if u:
                tot = [a + b for a, b in zip(tot, u)]
        for block in log.split("--- ask")[1:]:  # each accepted act step: does its final name a var it did not declare?
            if "\nREFUSED" in block:
                continue
            lines = block.splitlines()
            decl = {int(m.group(1)) for l in lines if (m := re.match(r"^\$(\d+) := ", l))}
            for l in lines:
                if l.startswith("final: act:"):
                    acts += 1
                    named = {int(x) for x in re.findall(r"\$(\d+)", l)}
                    reuse += bool(named - decl)
    print(f"{d:22} runs {runs:2}  cache read {tot[0]:7,}  cache write {tot[1]:7,}  uncached {tot[2]:7,}  output {tot[3]:6,}"
          f"  | act steps {acts:3}, reusing an earlier var {reuse:3}")
