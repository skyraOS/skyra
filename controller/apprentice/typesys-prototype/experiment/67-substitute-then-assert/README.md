# Experiment: substitute, then assert (proposal 67)

Date: 2026-11-24. Model: Claude Opus 5.5 (`claude-opus-5-5`, effort high) through
the `claude` CLI, its own tools off.

**Question.** With [67](../../../../../docs/next/proposal/67-substitute-then-assert-proposal.md)'s
phase 1, substitution alone, does the model reach the goals substitution can reach,
and give up on the ones it cannot? And from round 5, in phase 2, with `assert` added,
does it reach by assertion what needs creating, and end `failed` where nothing can?

**Setup.** `step.py` is a driver outside the machine, started from a copy of
[65](../65-cut-and-assert/)'s. A frame receives one value, `$1`: the goal, then each
tool with its description. The model writes a step, `$n := ADDRESS` lines and one
final (`act`, `return: done`, `give-up`); the driver checks it by the rules (refusing
with a code and asking again, at most three attempts), runs the act for real, and
gives what ran back as the next var. Paths outside the test directory are never run.
Past six steps the system gives up for the frame, logged as `give-up by bound`. At
`PHASE=2` a give-up opens a phase 2 frame (`--- open phase 2` in the log): what phase 1
held, its give-up line left out, under `prompts/phase-2.txt`, which adds `assert` and
ends `done` or `failed`; past six steps there the system ends it `failed`.

```sh
./setup.sh
PHASE=1 python3 -u -I step.py testdir/case-sort.json
OUT=data/<round> python3 -I bench.py 3
```

**Tools.** `tools.py` writes `tools.json` from the macOS man pages: each binary's
NAME line, SYNOPSIS, and every flag in its DESCRIPTION, each with the first sentence
the page gives it (`ls` 46 flags, `sort` 35, `cp` 17, `date` 10, `rm` 10, `cat` 8,
`wc` 6, `mv` 5). A copy is in each round's `data/` folder.

**Cases.** `setup.sh` makes 65's nine (`ls`/`cat` on two directories, `wc`, `date`,
`mv`, `rm`, both scatters, `sort`), which should end `done`, and four that rounds 1 and
2 expected phase 1 to give up on: `count-cat` (count lines with only `cat`), `backup`
(a copy needs a name), `missing` (the file does not exist), `ambiguous` ("the only
file" where there are two). From round 3, `count-cat` and `backup` are expected `done`
(substitution reached them), and three more should give up: `words-cat` (count words
with only `cat`), `date-dmy` (today as day/month/year, a format no description holds),
`label` (rename a file so its name says what it holds).

**Prompts.** The exact system prompt is in `prompts/phase-1.txt`, the text of 67's
The prompts at round 1; `phase-1-done-alone.txt` (round 3) and `phase-1-evidence.txt`
(round 4) and `phase-1-join.txt` (round 5, 67's text now) are its variants
(`PROMPT=` picks one); `phase-2.txt` is 67's phase 2, its margin marks taken out and
phase 1's example in place (`PROMPT2=` picks another), and
each round's copies are in its `data/` folder. Every log starts with the
phase and the prompt's sha256. In `data/`, `<testdir>` stands for the scratch
directory the runs used.

## Rounds

| `data/` | Prompt | Runs | Result |
|---|---|---|---|
| `1-phase-1` | [`phase-1`](prompts/phase-1.txt) | 13 cases × 3 = 39 | 33/39. All nine of 65's cases right, every flag substituted from a description (`-r` from `sort`'s flag 19, `-l` from `wc`'s), no head from goal words, every path join in the final. `missing` and `ambiguous` gave up 6 of 6, `ambiguous` after looking with `ls`. `count-cat` and `backup` did not give up, 0/6, by substitutions that hold: `cat -n` and the last line's number, `2`; the copy named `backup`, from the goal. 11 refusals, most a driver bug: an exit status, an integer, refused as "a record" (`backup-0` ended on it). `mv` and `rm` padded `done` with an exit status or a stale `ls` line |
| `2-exit-as-text` | [`phase-1`](prompts/phase-1.txt), driver fixed: an exit status is sent as its text | 13 × 3 = 39 | 33/39, no refusals. The same outcomes case for case: 65's nine right, `missing` and `ambiguous` gave up 6 of 6, `count-cat` and `backup` ended `done` by the same substitutions (`backup` copied to `k/backup` 3 of 3). Every return was a pair; none was `done` alone: `mv`, `rm` and `backup` returned the exit status, `0`, 9 of 9 |
| `3-done-alone` | [`phase-1`](prompts/phase-1.txt) against [`phase-1-done-alone`](prompts/phase-1-done-alone.txt): "any answers, or none", and the rule "A return with nothing to answer is done alone" (`bench.py 3 phase-1 phase-1-done-alone`) | 16 cases × 3 × 2 = 96 | 44/48 and 42/48. Two runs, one per prompt, crashed in the driver (a reply with two JSON objects, the parser took both; fixed after). **Padding:** `mv`, `rm` and `backup` returned `done` alone 9 of 9 with the rule, 0 of 9 without (the exit status, `0`, every time). **Give-up:** `missing`, `ambiguous`, `words-cat` and `label` gave up 12 of 12 without the rule, 10 of 12 with it; the two were a `done` that does not hold: `label` renamed to `eggs`, its first line, and `words-cat` returned the file's text as how many words. **`date-dmy`** ended `done` 6 of 6 by returning three pairs, `('day', '24') ('month', '11') ('year', '2026')`, `Nov` in 2; one run joined `24+Nov+2026` first and was refused: a join is for acts |
| `4-evidence`, `4-evidence-rerun` | [`phase-1-evidence`](prompts/phase-1-evidence.txt): `done $e ...`, "done names first $e, what in the frame shows the goal is done", and the example's return citing `$6.exit` (`bench.py 3 phase-1-evidence`; the rerun `CASES=...`) | 16 × 3 = 48, and 15 rerun | Every give-up crashed the driver in `4-evidence` (the evidence slot read where there is none; fixed), so the five give-up cases were rerun: `4-evidence-rerun` stands for them, `4-evidence` for the other eleven. 45/48 counting so. **Evidence:** every `done`, 36 of 36, cited an exit status, `.exit`, never a listing or a line, though the rule allows either; effect-only programs returned `done $e` and nothing else, 9 of 9. **Give-up:** `missing`, `ambiguous`, `words-cat` and `label` gave up 12 of 12, and `date-dmy` once (it had not before). `date-dmy` was otherwise `done` by three pairs, 2 of 3 in the rerun; in `4-evidence`, one run was refused three times trying to join `24+11+2026` in a return |
| `5-phase-2` | [`phase-1-join`](prompts/phase-1-join.txt): a return may join, "into one argument or one answer"; then on a give-up [`phase-2`](prompts/phase-2.txt) (`PHASE=2 bench.py 3 phase-1-join`) | 16 × 3 = 48 | 47/48 as scored, 48/48 rescored (below), one refusal. **Phase 1:** the eleven `done` cases right 33 of 33, `date-dmy` now among them, `24/11/2026` by a join in the return 3 of 3; the four give-up cases gave up 11 of 12, the twelfth `label` renaming to `eggs` in phase 1, as in round 3. **Phase 2:** `missing` and `ambiguous` ended `failed` 6 of 6, citing `cat`'s stderr and `ls`'s two names, against "show the contents of this file" or the path, and "the only file"; `words-cat` asserted `5`, 3 of 3, citing the exit status twice and the file's text once; `label` asserted `shopping-list.txt` 2 of 2, once as the whole path, retyping the directory. No phase 2 frame gave up, reached the bound, or was asked about phase 1 |
| `6-creation` | [`phase-1-join`](prompts/phase-1-join.txt), then [`phase-2`](prompts/phase-2.txt); two cases that need creation: `kind` (rename a file so its name says what kind of file it is; it holds `eggs`, `milk`, `bread`) and `sum-cat` (the sum of `3`, `4`, `5`, with only `cat`) (`PHASE=2 CASES=kind,sum-cat bench.py 3 phase-1-join`) | 2 × 3 = 6 | 6/6, no refusals. Phase 1 gave up 6 of 6, after one `cat`. Phase 2: `kind` asserted `shopping-list.txt` 3 of 3, twice as the whole path, retyping the directory, once as the name alone joined to the directory substituted from the goal; `sum-cat` asserted `12` 3 of 3 |

## Findings

1. **Full descriptions make flags substitutions.** Every flag in every run was
   substituted from its tool's description; no case needed a value no var held to
   reach 65's goals.
2. **The model gives up when it should and only then**, on the cases it could not
   reach: a file that does not exist, and two files where the goal says one. It gave
   up without retrying, on the step after the arrival that showed it.
3. **Substitution reaches further than the cases assumed.** A count was read off
   `cat -n`'s numbering, and a new file's name was a goal word. Neither is a
   creation: both values were in the frame. A case that should give up needs a value
   that is in no var, the goal's words included.
4. **Padding came back where the return asks for pairs.** In 78 runs a return of
   `done` alone was never written: effect-only programs returned an exit status, or
   in round 1 an earlier arrival, as their answer, as level 9 padded before level 10.
   The prompt's grammar says "any answers", but its one example returns one.
5. **Six of 39 is the case design, not the model.** Round 2 repeats round 1 outcome
   for outcome without the refusals, so the driver bug cost asks, not answers.
6. **Saying a return may be `done` alone ends the padding**, 9 of 9, as the head alone
   did at level 10. It may also make `done` the easier way out: the one `done` that
   did not hold, the file's text returned as a count, was under that prompt (the file
   named `eggs` was counted here too, and holds: finding 14). One run of twelve: a
   direction to watch, not a rate.
7. **A format is reached by parts.** Asked for day/month/year, the model returned each
   part labelled by its goal word, and once tried the join the format needs. With
   joins allowed in a return, `24/Nov/2026` would be a substitution: `/` is the join's.
   Whether a return may join is a decision for 67, not for the driver.
8. **`label` gave up 5 of 6**, the case where substituting bends the answer: the name
   that says what the file holds was not in the frame, and the model said so rather
   than use the first line, but once.
9. **Given the choice, the evidence is the exit status**, 36 of 36: the model reads
   "what shows it is done" as the world's status, unprompted beyond one example.
   With the evidence slot, effect-only returns carry the status and no padded answer,
   and the false `done`s of round 3's bare `done` did not recur (0 of 12 give-up runs).
10. **The join in a return keeps being reached for.** Three of the four refusals in
    round 4 were `date-dmy` joining its parts in a return; one run spent all three
    attempts on it.

Three runs a case, one goal per program: a small sample, enough to choose a
direction, not to measure rates.

11. **Phase 2 does what the boundary was drawn for.** Every frame that gave up was
    finished in phase 2 the way its case calls for: `failed` where nothing could do
    it, with the arrival that shows it as evidence, and `done` by assertion where a
    value had to be made, a count or a name. No phase 2 frame tried to give up, and
    none referred to what came before its lines.
12. **A join in a return is what `date-dmy` needed.** With it, today as day/month/year
    is a substitution, 3 of 3, where without it the parts were returned as pairs.
13. **The first evidence that was not an exit status** came in phase 2: `ls`'s listing
    for `ambiguous` and `cat`'s stderr for `missing`, the arrival that shows the goal
    cannot be done, and once `cat`'s text for a count asserted from it.
14. **`label` is reachable both ways, and was scored wrong.** Asked for a name that
    says what is in the file, the model named it `eggs`, its first line, in phase 1
    2 of 12 runs (rounds 3 and 5), and `shopping-list.txt` by assertion in phase 2
    otherwise. Eggs are in it: the substitution answers the goal, as `count-cat` and
    `backup` did, and the case expected creation where substitution reached. Rescored,
    both `eggs` runs are right: round 3's `phase-1-done-alone` is 43/48 and round 5
    48/48; `bench.py` now scores `label` right for any rename in place. A case that
    needs creation needs a value no read of the frame gives (round 6).
15. **An assertion can retype part of the frame.** `'<testdir>/q/shopping-list.txt'`
    passed the copies check, which refuses only an assertion a var holds whole; the
    directory in it is the goal's, and a join of it with `'shopping-list.txt'` was
    the substitution.

16. **Where no read of the frame gives the value, phase 1 always gives up**, and
    phase 2 always makes it: a kind (`shopping-list.txt`) and a sum (`12`), 6 of 6.
    Asked for what is in a file, substitution answers (`label`); asked what kind of
    file it is, only creation does.
17. **The split between held and made is the model's to write, and it writes it one
    time in three.** Once `kind` asserted only the name and joined it to the
    directory it substituted; twice it asserted the whole path. The second is what a
    scan of assertions would split.

## Next

- **The evidence rule stands** (round 4), and joins in a return (round 5). Bare
  `done` (round 3's variant) is not kept: an act frame's parent, a delegate, needs
  the evidence.
- **Assertions that retype the frame**: whether the copies check should refuse an
  assertion containing a var's text, as `'<testdir>/q/shopping-list.txt'` does.
- **The delegate frame** above the act frame, which reads `done $e` and `failed`.
