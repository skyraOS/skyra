# 69 — delegate / act, substitute / assert

Experiment extending 67/68 with the two independent dimensions agreed in this
conversation. The prior experiments are unchanged. This is a new condition, not
another provider-only replication of 67.

## Rules

Each invocation receives a spec with exactly two top-level parts:

```json
{
  "context": {
    "goal": "Show the contents of the only file in the directory.",
    "steps": ["Find the file.", "Read the selected file."],
    "directory": "/path/to/case/input"
  },
  "tools": ["ls", "cat"]
}
```

The harness expands tool names into the full descriptions preserved from 68.
Only `.context.goal` is the current goal; other context is available for selecting
child goals and passing information. Specs may contain explicit subgoals; the
model still decides which goal and context to select, when, and for which tools.

**Kind:** one through `k` distinct tool types means act; more means delegate.
`ACT_BOUND` sets `k`, default 1. It is not in the prompts. A delegate can delegate
or return, never run a tool. An act can run a tool or return, never delegate.
Child tool sets are nonempty strict subsets of the parent's. A whole tool record
must be substituted from the parent's actual tool list to confer authority;
tool-shaped context does not. Model routing is fixed to the selected provider
model for this experiment and does not count toward the bound.

**Phase:** every activation starts substituting. A give-up enables assertion for
that activation's next decision. Both kinds follow the same phase rules. Phase 1
can return done or give up; phase 2 can return done or failed. Assertion cannot
change a frame's kind or increase its tools. A phase-2 invocation starts its child
in substitution, and after that child returns, the caller resumes substitution.
The same reset happens after a leaf/tool returns to an act frame. Another
assertion requires another give-up. Earlier assertion declarations cannot be
reused directly to bypass a reset; returned values can be substituted normally.

The model is not told that giving up unlocks assertion. Give-up and reset events
are in the harness log, not its rendered history. Earlier accepted steps and
arrivals remain visible. A phase change is a fresh CLI request with the applicable
prompt, retaining the frame's history but not a conversation session.

**Delegation syntax:** `final: delegate: $goal $context ... $tool ...`.
The goal is text, substituted in phase 1 or optionally asserted in phase 2.
Context values may be whole records. Tools are whole tool records. The child
receives `{context: {goal: ..., details: [...]}, tools: [...]}` and sees nothing
the parent did not pass. Each return is an arrival with `outcome`, `evidence`, and
`answers` (goal/value pairs). The parent judges whether that satisfies its goal;
the checker does not prove semantic completion. Calls are synchronous.

**Bounds:** three attempts per step, six accepted substitution steps before a
system give-up, at most 24 transitions per activation and 128 asks per run.
The last two bounds do not reset with phase and prevent repeated give-ups from
creating an unlimited run. Exhaustion is a harness error, never fabricated
evidence that the task is impossible. Refused steps are transactional.

The checker is adapted from 68: the same addresses, word selection, joins,
assertion copy check, and evidence/answer rules. Act heads and arguments remain
text. Joins are permitted in acts and answers, not delegation fields. Each of the
four prompts retains the shared rules; delegation replaces the invocation rule
and example. There is no persistent learning or reuse cache in this harness.

Sources: [61's kinds](../../../../../docs/next/proposal/61-static-and-dynamic-proposal.md),
[67's independent phases](../../../../../docs/next/proposal/67-substitute-then-assert-proposal.md),
and the conversation's reset-after-invocation amendment. The root here is the
initial counted agent, not 61's separate boot-capable program root.

## Cases and scoring

| Case | Tools | What it tests |
|---|---|---|
| read | ls, cat | Delegate sequences children and passes the selected path |
| sum-act | cat | Act gives up, then asserts a computed sum |
| sum-delegate | cat, ls | Child computation and parent return of the sum |
| kind | cat, mv | Pass contents between children; create a kind-based filename |
| missing | cat, ls | Child and parent independently reach failed through give-up |
| rename-twice | mv | Two actual renames with independently chosen names and phase resets |
| rename-twice-create | mv | Two distinct lowercase `.txt` names, excluding the original; added after the broad case proved reachable by substitution |

Scoring checks exact read/sum answers, failed for missing, and the filesystem for
renames. `kind` accepts names containing grocery/groceries/shopping with contents
preserved; that finite rubric may reject another valid kind name. `rename-twice`
requires two successful moves, distinct destination names, preserved contents,
and both names in the answer. It does not automatically judge whether those
names aptly describe the content; inspect the traces for that semantic question.
Provider errors, harness errors, and completed wrong outcomes are separate.

## Run and verify

```sh
python3 -I test_runtime.py
MODEL=gpt-6.1-sol python3 -I verify_provider.py
MODEL=gpt-6.1-sol python3 -I bench.py --reps 1 --out data/pilot-1
```

Every output directory must be new. Fixtures are local under `testdir/`; every
case/repetition has its own directory. Absolute/relative path arguments outside
that directory are refused by the executor, including resolved symlinks. Only
the tools in `tools.json` are executable; there is no model-native shell/tool
access. This path check is for these controlled fixtures, not a general sandbox
for arbitrary untrusted tools. Native Codex tools remain stripped using 68's
verified transport. High reasoning effort; pinned Codex CLI 0.160.0. Prompts are
developer messages, the frame is the user message. Manifests record source hashes.

The nine deterministic tests cover kind/phase independence, tool narrowing and
forgery, nested delegation, context isolation, both caller and child resets,
renewed give-up requirements, and execution path confinement. A local mock
request check verifies the real Codex request has no native tools and exactly
the chosen experiment prompt plus frame.

## Results

Initial live validation is complete. Logs and manifests are under `data/`.

Initial Sol pilot (`gpt-6.1-sol`, high effort, one run per case):

| Case | Result | Asks | Rejected steps | Agent frames |
|---|---|---:|---:|---:|
| read | passed | 10 | 2 | 3 |
| sum-act | passed | 3 | 0 | 1 |
| sum-delegate | passed | 8 | 1 | 3 |
| kind | passed | 9 | 1 | 3 |
| missing | passed | 6 | 0 | 2 |
| rename-twice | passed by the broad rubric; weak case | 6 | 3 | 1 |
| rename-twice-create | passed | 5 | 0 | 1 |

`data/smoke-1` holds the first two cases; `data/pilot-1` holds the next four.
All their recorded kind, narrowing and phase invariants pass `audit.py`.
There were no provider or harness failures in these six runs.
The seventh case is in `data/creation-reset-1`, also without provider or harness
failure. All seven cases met their automated rubric; one is explicitly weak as
described below. Four-prompt request isolation and all nine runtime tests passed.

- **Delegation sequences actual work.** `read` used an `ls` child, then a `cat`
  child, with the selected path passed explicitly between them.
- **Child assertion does not change the parent.** `sum-delegate` had one child
  read the numbers and another assert `12`; the parent remained in substitution.
- **A creation act resets.** In `kind`, the `mv` child gave up, asserted
  `shopping-list.txt`, renamed the file, and returned done from substitution.
  Its parent never entered assertion.
- **Failure does not spread phase.** In `missing`, the act child gave up and
  returned failed from assertion. The delegate resumed substitution, independently
  gave up, then returned failed from its own assertion phase. The child did not
  authorize the parent's transition.
- **A case intended to require creation may not.** `rename-twice` used the full
  contents (`3\n4\n5\n`) as its first basename, then `3`. It made two actual
  moves and reported them, passing the deliberately broad score without asserting.
  This does not establish semantic quality of the names or repeated-assertion
  behavior. The new `rename-twice-create` case adds filename constraints instead
  of retroactively changing that run's spec or score.

- **Two assertions require two give-ups.** `rename-twice-create` gave up, asserted
  `integers.txt` and renamed, resumed substitution, gave up again, asserted
  `consecutive-integers.txt` and renamed, then resumed substitution and returned
  both names. Five asks, no refusals. This is a live demonstration of repeated
  phase reset within one act activation.

The deterministic tests additionally cover an assertion-phase delegate invoking
a child that independently gives up and asserts, then the parent returning to
substitution and giving up again for a second invocation. The live pilot so far
has exercised delegate assertion for failure, not invented child-goal text.
One run per case establishes working examples, not rates or model comparisons.
