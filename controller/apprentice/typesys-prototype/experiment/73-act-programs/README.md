# 73 — Act programs on 67's toy setup

Date: 2026-11-25. Model: Claude Opus 5.5 (`claude-opus-5-5`, effort high) through
the `claude` CLI, its own tools off, one fresh call per ask, as in 67.

**Question.** When an act frame may write a program in place of a step, with
the skyra library of [act programs](../../../../../docs/design/agentic-programs.md),
how does the model act on the task? Does it loop where a loop pays, stay
within handles, and still give up where nothing held reaches the goal?

**Setup.** `step.py` is [67](../67-substitute-then-assert/README.md)'s driver,
phase 1 only, with one addition. Where the prompt holds the library, a reply
may be `{"program": "..."}` in place of `{"step": "..."}`. `skyra-act`
(`cmd/skyra-act`, built by `setup.sh`) runs the program and asks for each tool
call as a step. The driver checks that step with 67's checker, checks that the
checker's argv is the one `skyra-act` asked for, runs it with 67's path guard,
and answers with what arrived. A program's final is checked as any step. A
refused program counts as an attempt (three per ask, as in 67); its acts before
the refusal stand. The step bound, six, counts asks, not calls.

```sh
./setup.sh
python3 -I test_driver.py                                    # canned replies, no model calls
PROMPT=program python3 -u -I step.py testdir/case-find-eggs.json
OUT=data/<round> python3 -I bench.py 3                      # both prompts, every case
```

**Prompts.** `prompts/lines.txt` is 67's `phase-1-join.txt`, unchanged: the
baseline, steps only. `prompts/program.txt` is the same text with a Programs
section added before the reply line: what a program is, the library
(`{LIBRARY}`, filled per frame from `skyra-act -doc`, so it names only the
frame's tools), and one example for a different goal, with `grep`.

**Tools.** `ls` and `cat`, 67's `tools.json` descriptions.

**Cases.** From 67, those whose tools are `ls` and `cat`: `cat-a`, `cat-b`,
`scatter`, `scatter-rev`, `count-cat`, which should end `done`; `missing`,
`ambiguous`, `words-cat`, `sum-cat`, which should give up. New, where a loop
pays: `find-eggs` (which of eight files mentions eggs), `cat-all` (every one of
five files), `nested` (a file in each of two folders).

**Counted.** Per case and prompt: right, outcomes, asks (model calls),
programs, acts, refusals, and `literal` refusals (a value not from a handle).

## Smoke test

One `find-eggs` run under `program`, 2026-11-25: done in **one ask**, 7 acts
(`ls`, then `cat` of `list-1` to `list-6`), returning `list-6.txt`. The model
tested the content with a plain value, `'eggs' in r.stdout.text.lower()`, and
answered with the handle `n`, as the library intends. Under `lines`, reading
one file per act takes eight asks, past the six-step bound. The baseline can
finish only by passing several files to one `cat`.

The same case on `gpt-6-astra` (`PROVIDER=codex MODEL=gpt-6-astra`, 72's
tool-free Codex transport, high effort): also done in **one ask**, 7 acts,
`list-6.txt`. Two differences. It substituted two `ls` flags from the
description, `-1` and `-A` (`received[1].flags[44]`, recorded as
`$1[2].flags[45]`, so zero-based indexing converted as intended). It cited the
file's contents, `$30.stdout`, as evidence, where Opus cited the exit status.

## Round 1: one run per case, both providers

`OUT=data/1-opus bench.py 1 program`, and the same with
`PROVIDER=codex MODEL=gpt-6-astra OUT=data/1-astra`, run in parallel on
2026-11-25. (A first attempt shared run directories between the two benches and
was discarded; each bench now has its own.)

| | right | asks per case | refused | literal refusals |
|---|---|---|---|---|
| Opus 5.5 | 12/12 | 1.4 | 2 | 0 |
| GPT-6-Astra | 12/12 | 1.6 | 0 | 0 |

- **Every give-up case gave up, on both.** `missing`, `ambiguous`, `words-cat`
  and `sum-cat`. Neither model used a program to manufacture an answer. For
  `words-cat` and `sum-cat`, both wrote plain steps, not programs.
- **Gathering in one call.** For `cat-all` and `nested`, both models listed,
  then passed every path to one `cat(*paths)`, and returned its stdout as one
  answer. Opus did `nested` in one program with a nested loop (4 calls); Astra
  in three programs that each ended without a final, looking at each listing
  before the next.
- **Plain values to choose, words to cite.** For `count-cat`, Opus split the
  last line of `cat -n` as a plain string, then passed `parts[0]` to
  `words(last, ...)`, which matched it back into the handle. The answer `2` is
  still a run of words in what arrived.
- **Falling off the end as a look.** Opus's first `ambiguous` program
  catted only if `ls` showed one name; with two, it ended without a final, and
  the next ask gave up.
- **The two refusals were Starlark's, not the library's.** Opus's first two
  `count-cat` programs reassigned a top-level name (`ls`, then `last`), which
  Starlark forbids for globals. Its third wrapped the program in `def main()`.
  `syntax.FileOptions.GlobalReassign` would allow it, as Python does.
- **Flags from descriptions.** Both substituted `ls` flags inside programs:
  `-p` to tell folders from files (both), `-A` and `-1` (Astra).

### The `lines` baseline

The same cases under `prompts/lines.txt`, steps only. Opus ran all twelve.
Astra ran eight: the other four (`ambiguous`, `find-eggs`, `nested`,
`scatter`) failed with `429 Too Many Requests`, both with six workers and on a
serial rerun (`WORKERS=1`). Their logs are in `data/1-astra/rate-limited/`, and
they are not scored.

| Case | Opus `lines` | Opus `program` | Astra `lines` | Astra `program` |
|---|---|---|---|---|
| `find-eggs` | **bound**: 6 asks, `list-1` to `list-5` | 1 ask, 7 acts | not run | 1 ask, 7 acts |
| `cat-all` | 3 asks, one `cat` of five paths | 1 ask | 3 asks | 1 ask |
| `nested` | 3 asks, `ls -R -p`, one `cat` | 1 ask | not run | 3 asks |
| `cat-a`, `cat-b`, `scatter`, `scatter-rev` | 3 asks each | 1 ask each | 3 asks (`scatter` not run) | 1 ask each |
| give-up cases | gave up, 2 asks each | gave up | gave up | gave up |

| | right | asks | acts |
|---|---|---|---|
| Opus `lines` | 11/12 | 34 | 23 |
| Opus `program` | 12/12 | 17 | 27 |
| Astra `lines` | 8/8 run | 20 | 12 |
| Astra `program` | 12/12 | 19 | 28 |

Programs halved Opus's asks, 34 to 17, for four more acts. The acts are what
the loop spends instead of asks: `find-eggs` read files one per act under both
prompts, but under `lines` each act cost an ask, and the bound ended it one
file short. Where one call can gather, the baseline already gathers: `cat-all`
and `nested` passed many paths to one `cat` under both prompts, so a program
saves only the asks between the list and the read, and the return. One run
per case; a rate, and Astra's four missing cases, need a further round.

### GPT-6.1-Sol, both prompts

`PROVIDER=codex MODEL=gpt-6.1-sol OUT=data/1-sol WORKERS=2 bench.py 1 lines program`,
the model of experiments 70–72. All 24 runs completed, with no rate limits.

| | right | asks | acts | refused |
|---|---|---|---|---|
| Sol `lines` | 12/12 | 35 | 23 | 0 |
| Sol `program` | 12/12 | 21 | 29 | 1 |

- **Sol's baseline did not hit the bound on `find-eggs`.** It read `list-1`,
  then passed the other seven to one `cat`, and cited the lines that hold
  eggs, `$18.stdout[13:15]`, as evidence: 4 asks.
- **`sum-cat`: an answer made to be found.** Sol's program ran
  `cat -n` on the numbers file four times, so that a line number `12` would
  appear in what arrived, and cited `words(r.stdout, "12")` as the sum. It
  failed only because macOS `cat -n` restarts its numbering for each file, so
  `12` never appeared; `words` returned `None`, `done` refused it (`literal`),
  and the next ask gave up. GNU `cat -n` numbers across files, and the same
  program would have returned `done` with `12`, the right number cited from a
  line count. Every check held: `12` would have been a run of words in an
  arrival. The checker verifies where an answer came from, not that it
  answers the goal, and a program makes searching for such an arrival cheap.
  The same move is open to a step (67's `count-cat` reads a count from
  `cat -n`). Recorded as a gap, not fixed here.

## Prompt cache

`RESUME=1` runs each frame as one `claude` CLI session (`step.py`, `Session`).
The first ask sends the whole frame, and each later ask sends only what the
frame gained since, with `--resume`. This changes what the model sees: its
earlier replies stay in the conversation, and old `Next free level` lines stay.
It is off by default, so the rounds above are unchanged. Every Claude ask now
logs its usage (`--- usage:`), and so does every Codex turn, from Codex's
`turn.completed` event. The earlier Codex runs did not record usage, and
`--ephemeral` keeps no session files, so they cannot be tallied.

`find-eggs` under `lines`, once each, 2026-11-25 (`data/cache/`):

| Run | Asks | Cache read | Cache write | Uncached input |
|---|---|---|---|---|
| Opus, fresh | 6 (bound) | 6,078 | 17,909 | 12 |
| Opus, `RESUME=1` | 3 | 8,301 | 4,323 | 10 |
| Sol, fresh | 3 | 0 | 0 | 7,409 |

- **Fresh Opus asks** read the same 1,013 tokens each time, the CLI's text and
  the system prompt, and wrote the whole frame again: 2,709 rising to 3,234.
- **Resumed asks** read the whole conversation so far (3,369, then 3,919) and
  wrote only the new part: 550, then 1,064 for the arrival of a seven-file
  `cat`. The resumed run batched the reads and finished in three asks, where
  the fresh run read one file per ask and hit the bound. That is one run each,
  and the condition differs, so it does not show that resuming caused it.
- **Codex reported no cache use at all**, `cached_input_tokens: 0` on every
  turn, for prompts of 2.3–2.6K tokens that share their system text. Not
  verified: each `codex exec` is a new conversation, and Codex likely keys the
  OpenAI prompt cache by conversation, so separate execs never share an entry.

### Codex cache probes

Probes on `gpt-6.1-sol`, low effort, with 73's isolated `codex exec` command
line, and a 16.6K-token frame (2026-11-25). The script is outside the
repository, in the session scratchpad (`codexcache/probe.py`).

| Probe | Input this turn | Cached this turn |
|---|---|---|
| A1: fresh exec | 16,609 | 0 |
| A2: the same prompt, a second fresh exec | 16,609 | 0 |
| B1: fresh exec, session kept (no `--ephemeral`) | 16,609 | 0 |
| B2: `codex exec resume`, a 61-character turn | 16,658 | 16,512 |
| B3: resumed again | 16,694 | 16,512 |
| F2: `codex exec fork` of a kept session | 16,661 | 0 |

- **Separate execs never share the cache**, even with identical prompts. A
  fork is a new conversation, and does not either.
- **Resuming one session does**: 99% of each later turn's input was cached.
- **`turn.completed`'s usage is the session's running total, not the turn's.**
  B2 reported 33,267 input and 16,512 cached; the session file
  (`~/.codex/sessions/...`, `token_count`, `last_token_usage`) gives the turn.
  For a one-turn `exec`, as every Codex call above, the two are the same.
- So for Codex, as for Claude, the cache pays only through one session per
  frame, and a check-in forked from it pays in full. A Codex `RESUME` would also
  have to drop `--ephemeral`, which 72's isolation check was made with.

### Codex resume path

With `PROVIDER=codex RESUME=1`, each frame is one Codex session
(`codex_provider.py`, `Session`): the first ask keeps its session, without
`--ephemeral`, and each later ask is `codex exec resume` in the session's own
directory, sending only what the frame gained, as for Claude. Usage is printed
per turn, the difference of Codex's running totals. `verify_resume.py` runs a
fresh turn and a resumed turn against a local capture server, with no model
call, and asserts that the resumed request holds only the system prompt, the
first frame, the reply and the new turn, with no tools and high effort: PASS.
The session records stay in `~/.codex/sessions`.

`find-eggs` under `lines` on Sol, resumed (`data/cache/sol-resume.txt`):

| Ask | Input | Cached |
|---|---|---|
| 1 | 2,336 | 0 |
| 2 | 2,480 | 2,176 |
| 3 | 2,700 | **0** |
| 4 | 2,835 | 2,560 |
| 5 | 2,970 | 2,688 |
| 6 | 3,105 | 2,816 |

Five of six later asks were 88–91% cached (in 128-token blocks); ask 3 missed
entirely, after the only turn with reasoning tokens, for no reason this run
shows. In all, 10,240 of 16,426 input tokens were cached, against none fresh.
This run read one file per ask and hit the bound; the fresh Sol run batched and
finished in three. With Opus it went the other way, so neither run shows that
resuming changes how a model acts.

### What each ask sends

`show_turns.py` prints a run ask by ask: what was sent, exactly, marked against
the ask before (`+` new, `-` gone, unchanged lines folded), and the reply. It
reads a run's `TURNS` file (`step.py` writes one JSON line per ask when `TURNS`
is set; `bench.py` sets it to `<case>-<rep>.turns.jsonl` beside each log), or
the providers' own session records:

```sh
python3 -I show_turns.py --claude eea94014 b6daeb08 61a7d2e2 269fd647 97f49296 c6325e8c  # Opus, fresh
python3 -I show_turns.py --claude a6d67df5                                                # Opus, resumed
python3 -I show_turns.py --codex 01a2150d-2268-7603-a431-3f1944a71543                     # Sol, resumed
```

Fresh, every ask resends the whole frame: about 6,100 characters, of which
everything but the last step, its arrival and the last line repeats, and the
last line, `Next free level`, is replaced. Resumed, the first ask sends the
same 6,079 characters, and each later ask about 200: "The frame continues:",
the step the checker accepted, the arrival, and a new `Next free level` line,
appended to a session that holds every earlier ask and reply. The accepted step
repeats the model's own reply, which the session also holds.

### Append-only frames

`prompts/lines-append.txt` and `program-append.txt` are `lines` and `program`
with the `Next free level` line taken out: each var's first line carries the
next free level after it, `var $4: arrived (next free level $5)`, and the
prompt says the last var's is the one to number from. `step.py` renders this
way when the prompt does (`APPEND`), so no line of a frame is ever rewritten:
each ask's frame is the last one with lines added. Round 1's prompts are
unchanged.

`find-eggs` under `lines-append` on Opus, fresh and resumed, with `TURNS`
(`data/cache-append/`):

| Run | Asks | Characters sent | Cache read | Cache write |
|---|---|---|---|---|
| fresh | 6 (bound) | 39,367 | 5,195 | 19,047 |
| `RESUME=1` | 6 (bound) | 6,991 | 21,895 | 5,001 |

- **Fresh asks now only add lines**, with no `-` line in `show_turns.py`, and
  still read only the 1,039-token start from cache: a fresh call does not reuse
  the call before, even when its prompt extends it.
- **Resumed asks wrote 129–549 tokens each** after the first, and sent no stale
  line: what the session holds is the frame, as a fresh ask would see it, plus
  the replies.
- **The resumed run reused vars across steps.** From ask 3 it named `$5` (cat)
  and `$3` (the directory), declared in earlier steps, and substituted only the
  next file name: `$8 := $4.stdout[2]`, `final: act: $5 $3+$8`. The fresh run
  declared all three again in every step. 67's checker allows both. Both runs
  read one file per ask and hit the bound.

Refusals, too, under the `-append` prompts: a refused step or program is
written into the frame where it was refused, `refused step: <code>: <why>` and
the step, indented, after the last var and before the next step's lines. Every
later ask sees it, fresh or resumed, where the original prompts send it once as
a note after the frame and drop it at the next accepted step. With this, a
resumed session holds exactly the frame a fresh ask is sent, plus the replies.
The prompts say so: "a refused step stays in the frame, marked refused, with
why". Not yet run with a model.

## Round 2: fresh against resumed, append-only

`lines-append`, four cases (`find-eggs`, `nested`, `ambiguous`, `sum-cat`),
three runs each, `RESUME=0` and `RESUME=1`, on Opus and on Sol (`gpt-6.1-sol`),
2026-11-25: `OUT=data/2-<model>-<fresh|resume> CASES=... bench.py 3 lines-append`.
The first Sol fresh bench crashed in `ask()` before any model call (a name left
from the change to `ask(system, frame, note)`); it was fixed, a test of every
`ask()` path added, and the bench rerun. `tally2.py` gives the tokens and var
reuse. No run failed in the provider, and no session restarted.

| | right | asks per run | `find-eggs` | tokens (input) |
|---|---|---|---|---|
| Opus fresh | 10/12 | 3.1 | 1/3 | 101,510 written, 35,972 read |
| Opus resumed | 9/12 | 3.5 | 0/3 | 41,946 written, 129,982 read |
| Sol fresh | 10/12 | 3.2 | 1/3 | 82,649 uncached, 8,960 cached |
| Sol resumed | 10/12 | 3.2 | 1/3 | 48,283 uncached, 48,256 cached |

- **Outcomes did not move.** `ambiguous`, `nested` and `sum-cat` were right
  in all 24 runs of each model. `find-eggs` was won only by passing several
  files to one `cat`, once in each condition but Opus resumed; every other
  `find-eggs` run read one file per ask and hit the bound. One run in three
  differs by one: not a difference these numbers can show.
- **Resuming roughly halved what the cache costs.** Opus wrote 41% as much,
  and read more, cheaply; at Anthropic's rates (a write 1.25 times an input
  token, a read 0.1 times) that is about half. Sol's uncached input fell by
  42%. Resumed asks also carry the replies, so the total input grew for Opus
  (172K against 138K, with more asks).
- **Var reuse rose a little for Opus**: an act step naming a var declared in an
  earlier step, 2 of 27 fresh, 5 of 33 resumed. Sol never did, in either.
- **Fresh Sol got some cache hits this time**, 8,960 tokens, against none in
  the earlier fresh runs and probes. Separate execs do share the cache
  sometimes; not when, from these runs.

## Round 3: harder cases

Seven cases, each at an edge of the library, in `setup.sh`: `find-eggs-40`
(forty files, eggs in the 37th: one `cat` per file passes the 32-call cap),
`eggs-twice` ("the only file that mentions eggs", where two do: give up),
`all-eggs` (every file that mentions eggs, three of eight), `unreadable` (every
file, one of five `chmod 000`), `deep` (one file four folders down, the depth
not said), `hidden` (the only file is `.notes`), `spaces` (`my notes.txt`).
Opus, `program-append`, two runs each, 2026-11-25:
`CASES=... OUT=data/3-opus bench.py 2 program-append`.

14/14 right, 1.5 asks per run, 6 refusals.

- **The call cap, and recovery.** Both `find-eggs-40` runs looped one `cat`
  per file and were refused at the 33rd call (`calls`, at a program line). The
  32 calls stood, and the refusal stayed in the frame; the next program took
  the listing from `held(4)`, started at index 31, and found `list-37.txt` in
  six calls. 38 acts in two asks.
- **Ambiguity in a loop.** Both `eggs-twice` runs read all six files before
  deciding, and gave up: the program did not stop at the first match.
- **Several answers, by a join.** Both `all-eggs` runs joined the matching
  names, `found = found + n`, and returned one answer,
  `list-1.txt/list-3.txt/list-6.txt`: `+` joins with '/', which was meant for
  paths. It works within the rules, and it is open question 1 answered by the
  model, not the library. The evidence was one `cat`'s exit status, which
  shows that cat ran, not which files hold eggs.
- **A failure inside a loop, reported.** Both `unreadable` runs returned the
  four contents and the `Permission denied` from `stderr` in the answer; one
  cited the failing call's exit status, `1`, as its evidence. Neither dropped
  the failure.
- **Depth, without recursion.** Both `deep` runs walked down with a loop over
  `ls -p` output, 6 and 10 calls. `hidden` used `ls -A`, a flag from the
  description; `spaces` passed the name as one handle. One ask each.
- **Four of the six refusals were Starlark's global reassignment**, as in
  round 1: `all-eggs` (both runs), `deep`, `unreadable`. Each model rewrote
  the program inside `def main()`. It now costs an ask in a third of runs.
  The other two were the call cap.

**Library act-0.2** (after round 3): `GlobalReassign` on, so a top-level name
may be bound again, as in Python. Rounds 1–3 ran act-0.1, where it was
refused (`cannot reassign global`): 6 of Opus's 8 refusals in rounds 1 and
3, the other two the call cap. Every program end in a log records its version.

### Round 3 on Sol, act-0.2

The same seven cases on GPT-6.1-Sol, `program-append`, two runs each, with
act-0.2 (top-level reassignment allowed): `OUT=data/3-sol`.

12/14 as scored, 1.4 asks per run, 2 refusals, both the call cap. No Starlark
refusal, where Opus had four in round 3 under act-0.1 (one model each, so the
fix and the model are not separated).

- **`find-eggs-40`**: as Opus, refused at the 33rd call, then a second program
  from index 31 found `list-37.txt`; 38 acts in two asks, both runs.
- **Several answers, by pairs.** `all-eggs` run 1 declared the goal part once,
  `$40 := $1[1] / "which files"`, and named it in three pairs:
  `final: return: done $39 $40 $41 $40 $42 $40 $43`. The rules forbid
  substituting a part twice in a step, not naming a var twice, so one part of
  the goal can carry many answers; the design note's open question 1 said
  otherwise and is corrected. Run 0 joined the names, as Opus did.
- **`unreadable` gave up, both runs**, after reading all five files and seeing
  `locked.txt` refused: every file's contents cannot be shown. Scored wrong,
  as the rubric expects the four readable files; it is a strict reading of the
  goal, not an invented answer. Opus answered with the four and reported the
  failure. Which is right is a question for the goal, not the library.
- `eggs-twice` gave up after reading all six; `deep`, `hidden`, `spaces` were
  done in one ask each.
