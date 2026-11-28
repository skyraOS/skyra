# 74 — Delegate programs, on 72's engine with 73's toy cases

Date: 2026-11-25. Tests [agentic programs](../../../../../docs/design/agentic-programs.md)
in both kinds of frame, library act-0.3 (act-0.4 from round 3): an act frame's program calls its
tools, as in [73](../73-act-programs/README.md); a delegate frame's program
delegates, and calls no tool. Built on
[72](../72-downloads-decomposition/README.md)'s engine (delegate frames, the
scheduler, check-ins, the substitute and assert phases, k), with 73's 19
`ls`/`cat` cases, before a Downloads run.

## What changed from 72

The engine is 72's, copied; without `PROGRAMS=1` it is 72 (72's 16 tests
pass on it, in `test_runtime.py`). With it:

- **A substitute-phase ask may be answered by a program**, `{"program": ...}`,
  run under `skyra-act`. Each step it writes is checked by 72's checker, as a
  program's step, then run. An assert-phase ask takes a step only.
- **A program's delegation blocks.** The child opens with no check-in, and it
  and its subtree run on the scheduler to the child's end while the program
  waits; the other frames keep their places in the queue. The child's return
  goes to the program as the arrival, not to the parent's inbox.
- **One program is one transition**, whatever it calls. A program that ends
  without `done` or `give_up` hands the next step back (`handed-back`).
- **The checker, for a program's step only:** a delegation has no check-in
  (one with a check-in is refused), and a `done` may cite a child's evidence,
  never a child's answer, as its evidence. A step's delegation still needs
  `check-in N`.
- **Prompts:** each kind's substitute prompt gets a Programs section
  (`prompts/act-programs.txt`, `prompts/delegate-programs.txt`), with the
  library section generated for the frame by `skyra-act -doc`.
- **Tools:** `ls` and `cat` (73's records) beside 72's seven, run by `Shell`
  in the case's directory with a path guard.

The five decisions behind these are in the design note's Delegate programs
section. Not ported: 72's `run.py` (replay and resume of a recorded run).

## Files

`setup.sh` builds `skyra-act` and makes `testdir/` and the cases, each a spec
in 72's shape (`context.goal`, then `directory` or `file`). `bench.py` runs
variants `k1-steps`, `k1-programs`, `k2-steps`, `k2-programs`, each run in its
own copy and scored from its events. `test_programs.py`: 9 offline tests with
canned replies — the k=2 root acting in one program, the k=1 root delegating a
listing child and one child per file (one transition, no queued returns, no
tool touched by the parent), a child's answer refused as evidence with the
calls before it standing, names bound by kind, programs in substitute only,
check-ins steps-only, the library section per frame, and the bench's scorer.

## Smoke run

GPT-6.1-Sol, `find-eggs`, k1-programs, one run (`data/0-smoke`): right, 23
asks, 8 frames, 2 refusals (both a child's return naming a received part as
an answer). The root's first program delegated the listing to an `ls` child
and handed back; its second looped over the `ls -l` lines of that child's
evidence, took each name as a handle with `words(line, fields[-1])`, delegated
one `cat` child per file, and stopped at `list-6.txt` citing that child's
evidence: six calls, one transition. The children mostly wrote one-call
programs; five gave up, and in the assert phase four of them returned `done`
with an asserted answer (`'no'`) and one `failed`, as 72's children could.

## Round 1: the four variants on Sol

GPT-6.1-Sol, five cases (`find-eggs`, `cat-all`, `nested`, `ambiguous`,
`missing`), two runs each, 2026-11-25:
`CASES=... OUT=data/1-sol bench.py 2 k1-steps k1-programs k2-steps k2-programs`.

| Variant | Right | Asks per run | Frames per run | Refusals |
|---|---|---|---|---|
| k1-steps | 10/10 | 9.0 | 2.4 | 16 |
| k1-programs | 8/10 | 8.4 | 3.4 | 26 |
| k2-steps | 10/10 | 4.5 | 1.0 | 8 |
| k2-programs | 10/10 | 2.9 | 1.0 | 6 |

- **At k=2, programs pay, as in 73.** `find-eggs` took one ask (seven calls)
  against 5.5 by step; 2.9 asks per run against 4.5.
- **At k=1, structure costs about twice the asks**, by steps or programs. By
  step, Sol made three frames: a listing child and one `cat` child given every
  name, since `cat` takes many paths. With programs it fanned out one child
  per file (`cat-all`: 7 frames, 14 asks), and the children often wrote a
  one-call program with no `done`, handing back an ask.
- **A wrong answer, from status read as a predicate** (`find-eggs` run 0).
  The `cat` child for `list-1.txt` gave up, then in the assert phase returned
  `done` with an asserted answer, `'Does not mention eggs.'`: status
  `completed`. The root's program took `completed` to mean a match, as the
  delegate prompt's own example teaches (`if r.status.text == "completed":
  done(...)`), and answered `list-1.txt`, citing that child's evidence,
  `list 1\nmilk\nbread\n`. The checker accepted it: it verifies provenance,
  not relevance, as in 73. Status says the child finished, not what it found.
- **A refusal-bound run** (`cat-all` run 0). The root's program joined every
  child's evidence into one, `evidence + r.evidence`, and the checker refused
  the done: 72's evidence is one var, never a join, which the library section
  does not say. The six children's calls stood; by step, the root then could
  not write a done the checker took (a whole record as evidence, a final naming
  undeclared vars), and met the refusal bound.
- **Mixing worked** (`find-eggs` run 1): after a refused program final, the
  root delegated by step with a check-in, handing one `cat` child a slice of
  the listing, `$5.answers[1].value[2:8]`; that child looped over it in a
  program, and the root slept, then answered `list-6.txt`.

Open, recorded rather than fixed: what a child's status means to a program
(finished, or found); whether the library section should state the checker's
shape rules (one var as evidence); whether a program should be told a call
with no `done` costs an ask.

## Round 2: k1-programs, with the example fixed

The delegate Programs example decided on status alone (`if r.status.text ==
"completed": done(...)`), which round 1's wrong `find-eggs` answer followed.
It now decides on what the child found, `... and words(r.evidence, "error")`,
and the section says a status means only finished or failed, not what was
found. Nothing else changed. Sol, the same five cases, two runs each:
`OUT=data/2-sol bench.py 2 k1-programs`.

8/10 again, 9.8 asks per run (8.4 in round 1), 3.8 frames, 16 refusals (26).

- **`find-eggs` is right in both runs**, and no root program took status alone
  for a match: each read the child's evidence or answers. Each fanned out one
  child per file, 8 frames and 23 asks.
- **`cat-all` met the refusal bound again** (run 1), exactly as round 1's run
  0: the root's program joined every child's evidence, `e = e + r.evidence`,
  the checker refused the done (evidence is one var), and by step the root
  alternated between a whole record and a joined evidence until the bound.
  Two of four `cat-all` runs with programs have now ended this way; none by
  step. Run 0 did not fan out: one `cat` child given every name, by step.
- **A new wrong answer, by step** (`ambiguous` run 1). The root's program
  delegated the listing and handed back; the `ls` child saw two files where
  the goal says one and returned `failed`. The root then wrote a step,
  `done`, citing that failed child's evidence, the `ls -l` listing, as both
  evidence and answer. The checker accepted it: a failed child's evidence is
  provenance, not support. Round 1's four `ambiguous` runs at k=1 were right.

## Round 3: the evidence rule in the library section

Library act-0.4: the library section's `done` line says the evidence is "one
handle and never a join", a rule 72's checker already held that the section
did not state. Nothing else changed. Sol, `cat-all`, k1-programs, four runs:
`CASES=cat-all OUT=data/3-sol bench.py 4 k1-programs`.

4/4 right, 5.5 asks per run, 3 frames, 5 refusals (four `literal`, one in the
root's first program, the rest in children). Rounds 1 and 2 had 2 of 4
`cat-all` runs with programs end at the refusal bound.

Not the whole story: no run fanned out. Every root delegated a listing child
and one `cat` child given every name, so there was one child's evidence to
cite, `done(r.evidence, ...)`, and nothing to join. The two failures came from
roots with one child per file. Four runs cannot separate the rule from the
shape the root chose; a case where fan-out is the natural split would.
