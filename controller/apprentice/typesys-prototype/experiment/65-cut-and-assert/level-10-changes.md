# Level 10: changes and rationale

Compared with level 9 (`prompts/level-9.txt`) of experiment 65, branch `typesys-prototype`, commit `43ffe5d`. Line numbers refer to `step.py` at that commit.

The prompt is in `prompts/level-10.txt`. The driver checks it at `LEVEL=10` (`check10` in `step.py`); round 12 ran it against level 9.

## Part 1: prompt changes

| # | Change | Rationale |
|---|---|---|
| 1 | Two kinds of assertion. Substitution: `assert $n := $c ...`. Hole: `assert $n := VALUE from $c ...`. `:=` always gives the value, `from` always gives the reason. | Level 9 used `from` for both kinds. Separating them means a substitution can be checked mechanically and a hole is the only place the model's own inference enters. |
| 2 | The literal rule is removed. A quoted word is one possible value of a hole. | A literal is just an assertion off a cut. Its old test ("holds for every goal") made the goal the identity; the cut is the identity now. Evidence: the only literal ever written in rounds 3 to 11 was `'-l'` for `wc`, 9 times. |
| 3 | New rule: "A hole is remembered with its cuts: the same words will mean the same thing again." | States what memory keys on. Replaces the literal rule and the "from the cut that shows it needs none" clause of the null rule. |
| 4 | VALUE is a cut `$v`, or what no var holds (`'-n'`, `null`, `exit(0)`, `exit(1)`). An ADDRESS is no longer a VALUE. | A value the frame holds is reached by cutting it, so both sides of a hole can be cuts. An arrived address as a VALUE was used 4 times in all rounds, against 152 for tools. |
| 5 | The example literal in the VALUE line is `'-n'`, not `'-l'`. | `'-l'` is the exact flag the `wc` case needs, so the old line gave that answer away. |
| 6 | Any var can be cut, tools included. "Assertions can never be cut. Cut only the goal and what arrived." is removed. | Tools and contexts are values like the rest of the frame. The cut line already says a cut is of a var, which keeps assertions out. |
| 7 | One head rule: the final's first assertion is the head; in an act, what is run; in a return, `exit(0)` or `exit(1)`. | Replaces two rules (act's first is a tool; return's first is an exit). The checker no longer decides what is runnable: a bad head fails in the world and the failure arrives as a var (finding 7). |
| 8 | `$1` is a series of values, the goal first. Addresses are `$1[1]`, `$1[1][2]`, `$1[2]`, not `$1.goal`, `$1.tools[1]`. | Goal, tools and contexts are all values of the frame, addressed the same way. |
| 9 | A return may be the head alone. "At least two" applies only to acts. | At level 9 all six `mv`/`rm` runs padded the return; at level 8 none did. The two-assertion minimum on returns was the cause. |
| 10 | A return's answers are holes: an arrived cut as the value, from a goal cut as the reason. | Makes the two roles explicit where level 9 used a two-part substitution "in order". The join line now covers acts only. |
| 11 | "From this step or from an earlier step of this frame" is shortened to "of this frame". | No final named an earlier step's assertion in 21 level-9 runs. It stays legal; it just isn't spelled out. |
| 12 | The null rule is folded into the act rule: "Where what is run needs no argument, assert null." | `null` is a hole's value, so the grammar already requires a `from`. Which words justify it is a weak-cut question, handled elsewhere. |
| 13 | Definitions added: Address, Substitution, Hole. | The two kinds of assertion need names the rules can use, and each definition says what the kind assumes. |
| 14 | The cut line introduces `$c`; the assert lines use it. | Level 9 used `$c` in the assert line without anything defining it. |
| 15 | Join semantics and "the final never cuts" moved out of the rules into the grammar. Ten rules become six. | They described what a line is, not something to refuse a step for. |

## Part 2: driver changes (`step.py`)

| # | Where | Change | Rationale |
|---|---|---|---|
| 1 | `SYSTEM9`, l.82-128 | Add the level 10 prompt and select it at `LEVEL >= 10`, with its own check and render. | Keeps level 9 runnable for the A/B. |
| 2 | `Frame.__init__`, l.183; `render9`, l.189-200 | Hold `$1` as a list, `[goal, *tools]`, and show it as `[1]: ...`, `[2]: ...`. | Prompt change 8. `resolve` already indexes lists by item and strings by line, so `$1[1][2]` works unchanged. |
| 3 | Cut check, l.217-218 | Accept an address into any held var. Drop the clause refusing `$1` outside `$1.goal`. | Prompt change 6. |
| 4 | Goal flag, l.224 | Mark a cut as "of the goal" only when its address is `$1[1]` or a part of it. Match on `$1[1]` followed by `[` or the end, so `$1[10]` is not caught. | Today the flag is "any cut of `$1`". With tools cuttable, a cut of a tool would satisfy the goal rule and the goal half of a return. |
| 5 | Assert pattern, l.227 | Accept `assert $n := $c ...` (substitution) and `assert $n := VALUE from $c ...` (hole), VALUE being `$v`, a quoted word, `null`, `exit(0)` or `exit(1)`. Refuse the old `assert $n from $c`. | Prompt changes 1 and 4. |
| 6 | Ownership, l.233-238 | A cut is owned once whether it is an assertion's value or in its reason. Record for each assertion: its value cut, its reason cuts, and whether any of them is a goal cut. | Rule 1, and the act and return checks need the roles. |
| 7 | `value` and `out`, l.288-295, l.419-428 | A hole with a cut as its value yields what that cut holds. Join with `/` only for a substitution of several cuts. | Prompt changes 4 and 10. |
| 8 | Final, l.256-257 | Require at least two assertions for an act only. | Prompt change 9. |
| 9 | Act head, l.259-262 | Remove the check that the head is a tool. | Prompt change 7. |
| 10 | Act goal rule, l.263-264 | Pass if any named assertion uses a goal cut, as value or reason. | "Uses a cut of the goal" covers both roles. |
| 11 | Return, l.266-270 | Head must be `exit(0)` or `exit(1)` and is exempt from the next check. Every later assertion must be a hole whose value is a cut of an arrived var and whose reason includes a goal cut. | Prompt changes 9 and 10. |
| 12 | Run, l.471 | Catch `FileNotFoundError`, `PermissionError` and `OSError` from `subprocess.run` and hand back an arrival: exit 127 or 126, the error in `stderr`. | With no tool check, a head that cannot be exec'd would crash the driver. The model should see the failure as a var. |
| 13 | `copies` check, l.271-276 | Keep, applied to quoted values. | It refuses a hole that retypes text a var holds, which should be a substitution. |
| 14 | Return output, l.465 | Print each answer with its reason words beside it. | Keeps logs comparable with levels 8 and 9, which returned (label, answer) pairs, without the model asserting the label. |

## Part 3: test changes

| # | Where | Change | Rationale |
|---|---|---|---|
| 1 | `setup.sh` | Add a reversed scatter case: two files where the one with notes in its name sorts second in `ls`. | At level 9 every scatter run took line 1 by position and never cut "with notes in its name". Reversing the order shows whether the selection has a reason. |
| 2 | `setup.sh` | Add one case that needs a flag other than `-l`. | The hole-with-quoted-value path has only ever been exercised by `'-l'`. |
| 3 | `bench.py` | Run level 9 against level 10. Add columns for holes, substitutions and the number of assertions in each return. | The three things to read off: whether `mv`/`rm` return the head alone, whether the tool is asserted as a hole from goal words, and whether reversed scatter is solved by position. |

## Risk

Rounds 4 to 6 showed that a layout change alone got the same content declined by the API. Level 10 keeps level 9's layout, but it changes the grammar, the definitions, the shape of `$1` and what can be cut all at once. If runs are declined or go wrong, split it: `$1` as a series first, then cuttable tools and the head rule, then substitution and hole.
