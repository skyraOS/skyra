# 76 — Downloads, delegate frames on Opus, act frames on Sol

Date: 2026-11-27. [75](../75-downloads-programs/README.md)'s engine and spec,
library act-0.6, k=1, the 128-ask bound, with one change: each kind of frame
asks its own model. Every delegate frame is Opus; every act frame is Sol. In
75, Opus and Sol split goals differently; this asks what each does when the
other holds the other half of the tree. And on a smaller snapshot, whether a
run finishes inside the bound.

## The snapshot

75's 500-entry subset cut again by `subset.py` to 100 root entries, in
proportion by kind, at least one of each of the 43 kinds, seed 75: 114 files,
7 folders, 5.1GB (hard links). Private, outside the repository:
`/private/tmp/skyra-experiment76-20261127-1/`.

## Changes from 75

- `step.py`: `ask(system, prompt, kind)` routes by the frame's kind.
  `DELEGATE` and `ACT` are `provider:model`; either left out is `PROVIDER`'s
  `MODEL`, so 75's runs are unchanged. The providers take the model as an
  argument.
- `run.py`: the manifest records `routes` and each CLI's version; a resume
  must keep the routes.

Run: `DELEGATE=claude:claude-opus-5-5 ACT=codex:gpt-6.1-sol python3 -I run.py SNAPSHOT --out DIR`.
