"""Writes tools.json: each binary's description, every flag its man page lists.

A tool is its name and its description (proposal 67): name, about (the NAME
line), usage (the SYNOPSIS) and flags, each flag with the first sentence of
what its man page says of it. Usage: python3 -I tools.py ls cat ...
"""
import json, os, re, subprocess, sys


def describe(name):
    page = subprocess.run(f"man {name} | col -b", shell=True, capture_output=True, text=True, check=True).stdout
    lines = page.splitlines()
    sec = lambda h: lines[lines.index(h) + 1:next(i for i in range(lines.index(h) + 1, len(lines)) if re.match(r"^[A-Z]", lines[i]))]
    about = " ".join(sec("NAME")).split("–", 1)[1].strip()
    usage = []
    for l in sec("SYNOPSIS"):
        if re.match(r"^ {5}\S", l.expandtabs()) and usage:
            break
        usage.append(l.strip())
    flags, cur = [], None
    for l in sec("DESCRIPTION") + (sec("OPTIONS") if "OPTIONS" in lines else []):
        l = l.expandtabs()
        m = re.match(r"^ {5}(-\S.*?)(?: {2,}(.*))?$", l)
        if m and not l.startswith("      "):
            cur = [m.group(1).strip(), m.group(2) or ""]
            flags.append(cur)
        elif cur and l.strip() and l.startswith("      "):
            cur[1] += " " + l.strip()
        elif not l.strip() and cur and cur[1]:
            cur = None
    first = lambda s: re.split(r"(?<=[a-z0-9)])\.(?:\s|$)", " ".join(s.split()))[0].strip() + "."
    return {"name": name, "about": about, "usage": " ".join(" ".join(usage).split()),
            # a line of prose that only looks like a flag has no description of its own
            "flags": [f"{t}  {first(d)}" for t, d in flags if len(first(d)) > 2 and " and " not in t]}


if __name__ == "__main__":
    out = {n: describe(n) for n in sys.argv[1:]}
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools.json"), "w"), indent=1)
    for n, d in out.items():
        print(f"{n}: {len(d['flags'])} flags")
