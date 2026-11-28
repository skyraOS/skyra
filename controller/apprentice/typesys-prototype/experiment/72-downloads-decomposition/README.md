# 72 — Downloads decomposition with progress and supervision

Based on experiment 71. The Downloads spec, seven read-only tools, readers,
Codex provider and model configuration are unchanged. Runtime and prompt changes
implement intermediate results, event-driven sleep and parent-controlled check-ins.
The delegate header and narrower-child-goal rule remain in place.

## Execution

Delegate/act determines which operations a frame may perform. Substitute/assert
determines whether it may create new values. These remain independent.

Delegation starts a child without blocking its parent. A child can return
`intermediate` repeatedly, then `done` or `failed`. Every result identifies the
child and has an increasing sequence number. Intermediate results remain in the
parent's frame; the child remains runnable without parent acknowledgement.

The scheduler is cooperative: one accepted step at a time, with runnable frames
in FIFO order. Model requests and tool calls are serialized; this is logical
concurrency, not simultaneous provider requests. `final: sleep` waits for a child
arrival or supervision event, with no polling or timer. A parent must finish or
halt its children before returning a terminal result.

After intermediate publication, arrivals, actions and delegation, execution
returns to substitution. Previously accepted variables, including asserted
values, remain usable. Creating a new value still requires giving up to assertion.
Created values and their aliases cannot be laundered into evidence or tool authority.

## Supervision

Delegation now ends with a positive transition allowance:

```text
final: delegate: $goal $tool ... check-in 12
```

After that many accepted transitions, the child pauses for a temporary parent
inspection. Rejected steps do not consume that allowance. The parent responds:

```text
final: continue: child-2 check-in 12
final: halt: child-2
```

Continue grants another allowance and leaves the parent's durable frame, variables
and phase unchanged. The inspection and response remain in the audit trace but
are absent from subsequent parent prompts. Independently published intermediate
results remain available. Halt cancels active descendants and delivers a durable
checkpoint containing the child's original spec, bindings, frame, results and
pending arrivals. The parent can use that checkpoint to delegate again.

An inspection pauses the selected child, not its descendants. A check-in never
grants assertion privileges. Ordinary parent steps can also halt a live child.
The child is not implicitly paused by an intermediate result; a separately due
check-in can pause it at the same transition.

The former 24-transition hard stop is removed. The global 128-request safeguard,
six attempts per step, six substitution steps before system give-up, and
one-command act bound remain. The root has no supervising parent.

## Validation and running

```sh
python3 -I test_runtime.py
MODEL=gpt-6.1-sol PROMPT=delegate-substitute python3 -I verify_provider.py
python3 -I run.py /private/tmp/skyra-experiment70-20261124-1/snapshot \
  --out /private/tmp/skyra-experiment72-20261124-1/run-1
```

Sixteen deterministic tests cover variable retention and provenance, independent
kind/phase restrictions, continuing after intermediate publication, parent work
while a child is live, ordered arrivals and wakeups, inspection forgetting,
durable halt checkpoints, subtree cancellation, crossing 24 transitions, and the
global request bound. Provider verification captures the real CLI request locally
and checks that only the exact experiment prompt and frame are sent, with no
native tools. It does not call a live model.

Private run output belongs outside the repository. The launcher archives sources,
hashes and traces, and reports intermediate/check-in/sleep metrics. Interrupted
provider runs can resume via `--resume`; replay checks both system and rendered
frame hashes.

## First Downloads run

Run on 2026-11-24 with `gpt-6.1-sol`, high effort, the same frozen snapshot,
and no changes to the implementation above. Private artifacts are at
`/private/tmp/skyra-experiment72-20261124-1/run-1`.

The run stopped at `refusal-bound`: 26 model requests, 11 frames (9 delegate,
2 act), depth 7, and four `list_directory` calls. There were nine sleeps,
zero wakeups, zero intermediate results and zero check-ins. No frame exceeded
three accepted transitions; child allowances ranged from 24 to 120.

Frame 11 attempted to return a terminal result after its first directory listing.
Its three attempts failed for distinct reasons:

1. Used the raw arrival variable directly in the final without declaring an alias.
2. Aliased the whole tool-result record as evidence, where text was required.
3. Used a tool's `about` description as an answer value, although it was neither
   arrived evidence nor a created value.

The scheduler stopped the whole run under the existing three-refusal safeguard.
There is no final activity synthesis. Two act branches were interleaved, and
parents slept while children ran, but this run did not exercise intermediate
delivery, wakeup or check-in decisions. Those remain covered by deterministic
tests, not demonstrated by this live run. The model also drifted between project
and uninspectable-evidence goals, so textual narrowing alone did not establish
useful decomposition. No automatic prompt or runtime changes were made in
response to this result.

## Retry extension

After the first run, the retry cap was raised from three to six at the user's
request, for both ordinary steps and inspections. `--resume RUN --extend-retries`
permits this exact engine change from an archived refusal-bound run. All prior
responses and tool results are replayed and prompt/frame hashes verified before
new requests begin at attempt four. Prompts, spec and provider are unchanged.

The continued run is saved at `/private/tmp/skyra-experiment72-20261124-1/run-2`.
All 26 prior requests replayed with matching prompt/frame hashes. Child 11
recovered on attempt six. The run eventually reached the unchanged 128-request
global limit (102 new provider calls), with no root synthesis. It created 15
frames at depth 7 and made 86 tool calls. There were nine rejected responses in
total, three terminal child returns, one intermediate result, 13 sleeps and four
wakeups. Both check-ins resulted in continue with another 24 transitions;
the longest-running frame reached 44 accepted transitions. No halt was selected.
The intermediate result woke its parent, which started another child while the
publishing child remained live. This run demonstrates those scheduler paths,
but does not establish that the decomposition solves the Downloads task.

## Run 2 bottlenecks and next changes

Frames 9 and 13 made 80 of the 128 requests. The snapshot root has 2,111
entries at 100 per page, and the act bound allows one command per request, so
the two frames together spent 42 requests on root pagination. Each frame
re-sends every arrival it holds: frame 9 ended at about 130KB, and its prompts
summed to about 4.2MB. Nine delegate frames spent about 20 requests restating
fragments of their parent's goal without a tool call. Siblings did not duplicate
work: 14 and 15 read files that 9's intermediate had only listed. Cousins did:
frame 3 split into "projects" (4, 5, 7, 9) and "activities" (6, 8, 10, 13), and
9 and 13 made 30 identical calls. Check-ins went only to the immediate parent,
which received the raw paused frame. No result or check-in rose above depth 5,
so the root never learned that any work was live.

Proposed changes:

1. **Share read-only tool results across frames.** The tools are read-only over
   a frozen snapshot, so a result keyed by its argv can be reused by any frame.
   This alone removes the 30 duplicate calls in run 2.
2. **Reduce pagination cost.** Allow larger pages, or several commands in one
   act step for listings, so a 2,111-entry directory does not cost 22 requests.
3. **Check-ins send a digest, not the raw frame.** The parent gets what the
   child has found and what it plans next, instead of a paused frame of 60–130KB
   with status `check-in`. Both run 2 check-ins were answered "continue 24"
   without evidence of progress.
4. **Make progress visible above the immediate parent.** Either pass
   intermediate results and check-ins up past the immediate parent, or refuse
   delegations whose goal only restates the parent's.

## Opus run

Run on 2026-11-24 with `claude-opus-5-5`, high effort, through the `claude` CLI
with its own tools off (`claude_provider.py`, selected with `PROVIDER=claude`).
The engine, prompts, spec, snapshot and bounds are those of Codex run 2. The
first attempt stopped at a provider error after 37 requests; it was resumed with
all 37 replayed and hashes matching, then stopped by hand at 110 requests, so
there is no summary or result file. Private artifacts are at
`/private/tmp/skyra-experiment72-opus-20261124-1/run-2`.

At 110 requests: 19 frames at depth 5, 68 tool calls, **zero duplicate calls**,
2 rejected steps, 6 give-ups (all phase-bound), one check-in (continue) and 14
terminal returns. No result had reached the root.

The decomposition differed from Codex's. Frame 3 delegated an inventory: its
child, frame 4, paged the root listing once (22 calls) and returned it. Frame 2
passed the 112KB listing down, and frame 6 cut one leaf goal per file from it
(`$1.context.details[3] / "ProjectPlan.pdf"`), each with only the reader for that
type. Thirteen leaves read 13 files, using `read_pdf`, `read_text` and
`read_office`, which Codex never called. Each leaf goal is a file name from
arrived evidence, so the decomposition kept provenance without creating a goal.

Two costs remain. The listing was carried in frames 5 and 6 as context, about
119KB each. The selection followed file names, mostly ones containing "project",
"proposal" or "plan", so audio, music production and code folders were not
inspected. Frame 15 read a 16-page PDF one page per request.

### Token cost, and the change it needs

The two Opus attempts used 111 calls and 3,371,617 input tokens, of which
3,214,234 were cache writes and 157,161 cache reads, plus 22,027 output tokens.
Every call rewrote its whole frame to the cache, because each call is a fresh
`claude -p` whose prompt is cached only under its exact text. The frame's tail
(`Next free level`, `Children (scheduler state)`) changes every step, so no call
matched the previous one. Probes on 2026-11-25 (about 36K-token frames, low
effort):

- Appending to a fresh call's prompt does not help: frames of 1, 2 and 3 parts
  each read only the 1,257-token system prompt. An exact repeat of a prompt is
  a full hit.
- **Continuing one session with `--resume` does.** Each resumed turn read the
  whole previous conversation from cache and wrote only the new part (about 35K
  per turn), so three turns wrote 107K tokens instead of 214K, and the saving
  grows with every step.
- A reply is charged as output when emitted and written to the cache on the next
  turn, as part of the history. Step replies are small next to arrivals.

**Needed change, not yet made:** the Claude provider should run each frame as one
CLI session. A frame's first request starts the session, and each later step
sends only what changed (new arrivals and scheduler state) with
`--resume <session_id>`. This changes what the model sees: its earlier replies
stay in the conversation, and old status lines stay rather than being rewritten.
Runs made this way are not directly comparable with the runs above. Session IDs
must be recorded in the trace so `run.py --resume` can replay them, and check-in
inspections should use `--fork-session` so they do not add to the child's session.

Calls through the CLI are not isolated, unlike Codex through `verify_provider.py`.
Even with `--system-prompt` and `--tools ""`, the CLI adds its own system text,
an environment block, the date and account details. This applies to both Opus
attempts.
