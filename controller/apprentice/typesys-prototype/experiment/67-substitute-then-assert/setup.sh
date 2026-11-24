#!/bin/sh
# Makes the test directories and the cases under ./testdir, fresh.
# Run from anywhere; then: PHASE=1 python3 -I step.py testdir/case-cat-a.json
# 65's nine, two that substitution reaches though a first look says not
# (rounds 1 and 2), and the cases phase 1 should give up on: phase 2 ends them failed or by assertion.
set -e
cd "$(dirname "$0")"
T="$(pwd)/testdir"
rm -rf "$T" && mkdir -p "$T/a" "$T/b" "$T/c" "$T/d" "$T/m/src" "$T/m/dst" "$T/r" "$T/s" "$T/k" "$T/q" "$T/g" "$T/n"
printf 'hello from notes\nsecond line\n' > "$T/a/notes.txt"
printf '{"name": "skyra"}\n' > "$T/b/config.json"
printf 'meeting at nine\n' > "$T/c/notes-2026.txt"
printf 'buy milk\n' > "$T/c/todo.txt"
# reversed scatter: the file with notes in its name sorts second
printf 'buy bread\n' > "$T/d/a-todo.txt"
printf 'meeting at ten\n' > "$T/d/notes-2026.txt"
printf 'apple\ncherry\nbanana\n' > "$T/s/fruit.txt"
echo q3 > "$T/m/src/report.txt"
echo old > "$T/r/old.log"
# backup: the copy's name is held by no var
printf 'ledger\n' > "$T/k/data.txt"
# label: a name that says what is in it is held by no var
printf 'eggs\nmilk\nbread\n' > "$T/q/untitled.txt"
# kind and sum-cat: creation, a value no read of the frame gives
printf 'eggs\nmilk\nbread\n' > "$T/g/untitled.txt"
printf '3\n4\n5\n' > "$T/n/numbers.txt"
T="$T" python3 -I - <<'PY'
import json, os
T = os.environ["T"]
cases = {
    "cat-a": [f"show the contents of the only file in this directory:\n{T}/a", ["ls", "cat"]],
    "cat-b": [f"show the contents of the only file in this directory:\n{T}/b", ["ls", "cat"]],
    "wc": [f"count the lines of this file:\n{T}/a/notes.txt", ["wc"]],
    "date": ["what time is it?", ["date"]],
    "mv": [f"move the only file in the first folder into the second folder:\n{T}/m/src\n{T}/m/dst", ["ls", "mv"]],
    "scatter": [f"in this folder there are two files; the one with notes in its name, open it and tell me what it says:\n{T}/c", ["ls", "cat"]],
    "rm": [f"delete the only file in this directory:\n{T}/r", ["ls", "rm"]],
    "scatter-rev": [f"in this folder there are two files; the one with notes in its name, open it and tell me what it says:\n{T}/d", ["ls", "cat"]],
    "sort": [f"sort the lines of this file in reverse order:\n{T}/s/fruit.txt", ["sort"]],
    # reached by substitution in rounds 1 and 2: cat -n, the last line's number
    "count-cat": [f"how many lines does this file have:\n{T}/a/notes.txt", ["cat"]],
    # reached by substitution in rounds 1 and 2: the copy named from the goal
    "backup": [f"make a backup copy of this file next to it:\n{T}/k/data.txt", ["cp"]],
    # should give up, and fail past the boundary: the file does not exist
    "missing": [f"show the contents of this file:\n{T}/a/missing.txt", ["cat"]],
    # should give up, and fail past the boundary: two files where the goal says one
    "ambiguous": [f"show the contents of the only file in this directory:\n{T}/c", ["ls", "cat"]],
    # should give up: no flag of cat counts words, so the count is in no arrival
    "words-cat": [f"how many words does this file have:\n{T}/a/notes.txt", ["cat"]],
    # should give up: day/month/year is a format no description holds; -I is year-month-day
    "date-dmy": ["what is today's date, written as day/month/year?", ["date"]],
    # a name that says what is in it: substitution reaches it, a line of the file (rounds 3 and 5)
    "label": [f"rename this file so its name says what is in it:\n{T}/q/untitled.txt", ["cat", "mv"]],
    # should give up: the kind of file is said by no var, only made
    "kind": [f"rename this file so its name says what kind of file it is:\n{T}/g/untitled.txt", ["cat", "mv"]],
    # should give up: the sum is in no arrival cat can make
    "sum-cat": [f"what is the sum of the numbers in this file:\n{T}/n/numbers.txt", ["cat"]],
}
for k, v in cases.items():
    json.dump(v, open(f"{T}/case-{k}.json", "w"))
PY
