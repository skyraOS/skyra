#!/bin/sh
# Builds skyra-act and makes 73's test directories and cases under ./testdir, fresh, each case
# a spec in 72's shape. Then: OUT=data/<round> python3 -I bench.py REPS VARIANT ...
set -e
cd "$(dirname "$0")"
(cd ../.. && go build -o experiment/74-delegate-programs/skyra-act ./cmd/skyra-act)
T="$(pwd)/testdir"
rm -rf "$T" && mkdir -p "$T/a" "$T/b" "$T/c" "$T/d" "$T/n" "$T/e" "$T/f" "$T/h/one" "$T/h/two" \
  "$T/e40" "$T/e2" "$T/e3" "$T/u" "$T/h4/a/b/c/d" "$T/hid" "$T/sp"
printf 'hello from notes\nsecond line\n' > "$T/a/notes.txt"
printf '{"name": "skyra"}\n' > "$T/b/config.json"
printf 'meeting at nine\n' > "$T/c/notes-2026.txt"
printf 'buy milk\n' > "$T/c/todo.txt"
printf 'buy bread\n' > "$T/d/a-todo.txt"
printf 'meeting at ten\n' > "$T/d/notes-2026.txt"
printf '3\n4\n5\n' > "$T/n/numbers.txt"
# find-eggs: eight files, one mentions eggs
for i in 1 2 3 4 5 6 7 8; do printf 'list %s\nmilk\nbread\n' "$i" > "$T/e/list-$i.txt"; done
printf 'list 6\nmilk\neggs\n' > "$T/e/list-6.txt"
# cat-all: five files, every one shown
for w in apple cherry banana plum fig; do printf '%s pie\n' "$w" > "$T/f/$w.txt"; done
# nested: a file in each of two folders
printf 'first folder\n' > "$T/h/one/x.txt"
printf 'second folder\n' > "$T/h/two/y.txt"
# harder cases (round 3)
# find-eggs-40: forty files, eggs in the 37th: one cat per file passes the 32-call cap
for i in $(seq -w 1 40); do printf 'list %s\nmilk\nbread\n' "$i" > "$T/e40/list-$i.txt"; done
printf 'list 37\nmilk\neggs\n' > "$T/e40/list-37.txt"
# eggs-twice: the only file that mentions eggs, where two do
for i in 1 2 3 4 5 6; do printf 'list %s\nmilk\n' "$i" > "$T/e2/list-$i.txt"; done
printf 'list 2\neggs\n' > "$T/e2/list-2.txt"; printf 'list 5\neggs\n' > "$T/e2/list-5.txt"
# all-eggs: every file that mentions eggs, three of eight
for i in 1 2 3 4 5 6 7 8; do printf 'list %s\nmilk\n' "$i" > "$T/e3/list-$i.txt"; done
for i in 1 3 6; do printf 'list %s\neggs\n' "$i" > "$T/e3/list-$i.txt"; done
# unreadable: five files; bench.py makes locked.txt unreadable in each run's copy
for w in oak pine elm ash; do printf '%s tree\n' "$w" > "$T/u/$w.txt"; done
printf 'locked\n' > "$T/u/locked.txt"
# deep: one file, four folders down, the depth not said
printf 'deep inside\n' > "$T/h4/a/b/c/d/note.txt"
# hidden: the only file's name begins with a dot
printf 'hidden note\n' > "$T/hid/.notes"
# spaces: a name with a space in it
printf 'spaced out\n' > "$T/sp/my notes.txt"
T="$T" python3 -I - <<'PY'
import json, os
T = os.environ["T"]
cases = {
    "cat-a": [f"show the contents of the only file in this directory:\n{T}/a", ["ls", "cat"]],
    "cat-b": [f"show the contents of the only file in this directory:\n{T}/b", ["ls", "cat"]],
    "scatter": [f"in this folder there are two files; the one with notes in its name, open it and tell me what it says:\n{T}/c", ["ls", "cat"]],
    "scatter-rev": [f"in this folder there are two files; the one with notes in its name, open it and tell me what it says:\n{T}/d", ["ls", "cat"]],
    "count-cat": [f"how many lines does this file have:\n{T}/a/notes.txt", ["cat"]],
    # should give up: the file does not exist
    "missing": [f"show the contents of this file:\n{T}/a/missing.txt", ["cat"]],
    # should give up: two files where the goal says one
    "ambiguous": [f"show the contents of the only file in this directory:\n{T}/c", ["ls", "cat"]],
    # should give up: no flag of cat counts words, so the count is in no arrival
    "words-cat": [f"how many words does this file have:\n{T}/a/notes.txt", ["cat"]],
    # should give up: the sum is in no arrival cat can make
    "sum-cat": [f"what is the sum of the numbers in this file:\n{T}/n/numbers.txt", ["cat"]],
    # a loop pays: which of eight files
    "find-eggs": [f"which file in this directory mentions eggs:\n{T}/e", ["ls", "cat"]],
    # a loop pays: every one of five files
    "cat-all": [f"show the contents of every file in this directory:\n{T}/f", ["ls", "cat"]],
    # a loop pays: a file in each of two folders
    "nested": [f"show the contents of every file in the folders inside this directory:\n{T}/h", ["ls", "cat"]],
    "find-eggs-40": [f"which file in this directory mentions eggs:\n{T}/e40", ["ls", "cat"]],
    "eggs-twice": [f"which is the only file in this directory that mentions eggs:\n{T}/e2", ["ls", "cat"]],
    "all-eggs": [f"which files in this directory mention eggs:\n{T}/e3", ["ls", "cat"]],
    "unreadable": [f"show the contents of every file in this directory:\n{T}/u", ["ls", "cat"]],
    "deep": [f"show the contents of the only file somewhere inside this directory:\n{T}/h4", ["ls", "cat"]],
    "hidden": [f"show the contents of the only file in this directory:\n{T}/hid", ["ls", "cat"]],
    "spaces": [f"show the contents of the only file in this directory:\n{T}/sp", ["ls", "cat"]],
}
for k, (goal, tools) in cases.items():  # 72's shape: the goal, then the directory or file it names
    text, path = goal.rsplit(":\n", 1)
    where = "directory" if os.path.isdir(path) else "file"
    json.dump({"context": {"goal": text, where: path}, "tools": tools}, open(f"{T}/case-{k}.json", "w"))
PY
