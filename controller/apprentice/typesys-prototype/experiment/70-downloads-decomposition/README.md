# 70 — Downloads decomposition

Run the broad Downloads question through experiment 69's independent
delegate/act and substitute/assert mechanics. The four system prompts,
`frame.py`, and `step.py` are byte-identical to 69. No investigative steps or
child goals have been added to the prompt or spec. The model chooses them.

`spec.template.json` is the approved context and tool list. The harness replaces
the snapshot-directory placeholder and expands the tool names using `tools.json`.
The goal asks for projects/activities suggested by files, supporting paths,
observations versus guesses, alternative explanations, and limitations. It does
not treat downloads or timestamps as proof that an activity happened.

## What changed from 69

- Task data: the Downloads spec and seven tool interfaces.
- Execution adapter: `Readers.execute` replaces the native-binary executor through
  69's existing `execute=` injection point. It is read-only and snapshot-confined.
- CLI transport sends the frame on stdin to avoid operating-system argument-size
  limits for large file inventories. Request-capture tests check that the actual
  model input remains exactly the same system-prompt text (developer role) and
  frame (user role), with zero native tools. No other provider changes.

All kind/phase/reset rules and bounds remain 69's: `k=1`, three attempts per step,
six substitution steps before a system give-up, 24 transitions per activation,
128 asks per run. The initial model is `gpt-6.1-sol`, high effort, through pinned
Codex CLI 0.160.0. No new goal-selection or synthesis heuristics are in the engine.

## Read-only tools

| Tool | Returns |
|---|---|
| list_directory | Up to 100 immediate entries in stable name order, types, sizes, next cursor |
| file_metadata | Actual format, size, captured original timestamps when available |
| read_text | UTF-8 text with line labels, byte cursor; long lines may span chunks |
| read_pdf | PDF page text and page references; no OCR |
| read_office | DOCX paragraphs, PPTX slides in presentation order, XLSX named sheets/cells |
| read_archive | ZIP member listing or one text member, without extracting files |
| media_metadata | Audio/video stream properties, duration and tags; no playback/transcription |

These return data, never summaries or task-specific passage selection. Most text
responses are capped at 12,000 characters/bytes with a continuation cursor. PDF
cursors are `page:offset`. Office/ZIP cursors are character offsets. Spreadsheet
formulas are not executed: cached values and formula text are labeled. Unsupported
formats, encrypted/corrupt inputs and binary ZIP members return explicit errors.
ZIP/XML member decoding is capped at 32 MiB. OCR and visual interpretation are
not available in this first run. Media metadata is capped at 12,000 characters.

Paths and symlinks are resolved and checked against the snapshot. Unknown tool
names cannot execute commands. External decoders use fixed argument lists and
timeouts; `ffprobe` permits only the file protocol. Credential/key-file content
is withheld, and recognizable key/token/assignment patterns are redacted. This
is best-effort redaction, not a guarantee that arbitrary documents contain no
secrets. The model also receives the approved constraint not to reproduce them.

## Snapshot and private artifacts

The first snapshot lives outside the repository at
`/private/tmp/skyra-experiment70-20261124-1/snapshot`.
It contains 6,256 files in 565 subdirectories (40,787,013,020 logical bytes).
APFS copy-on-write clones preserve contents without allocating another full copy.
Hidden entries and symlinks are excluded (146 exclusion entries). The manifest
records original file sizes and timestamps and checks each source for modification
during its clone. This is a per-file capture, not an atomic filesystem snapshot
of the whole folder. Source files are not modified.

The private parent directory has mode 0700. Source paths, filenames, full traces,
decoded contents, and the model's report remain there, outside Git. The repository
holds the reusable harness, tests and non-content experiment summary. Temporary
storage should not be assumed permanent; the snapshot can be regenerated, but a
new capture is a different dataset.

```sh
python3 -I test_readers.py
MODEL=gpt-6.1-sol python3 -I verify_provider.py
python3 -I snapshot.py ~/Downloads /private/tmp/skyra-experiment70-NEW
python3 -I run.py /private/tmp/skyra-experiment70-NEW/snapshot \
  --out /private/tmp/skyra-experiment70-NEW/run-1
```

Output directories must be new. Each run saves its expanded spec, source snapshot,
source hashes, event log, model result when available, and mechanical summary.
No factual "pass" is assigned automatically: groundedness and coverage require
review of the findings against the cited files. Returning `done` alone is not
proof that the broad task was completed well.

## Validation and results

Seven tests passed: confinement/unknown tools, listing pagination, long UTF-8
pagination, credential/binary handling, archive member reads without extraction,
Office locations/cached values/slide order, and byte identity with 69's prompts
and runtime. Real snapshot samples decoded successfully for PDF, DOCX, PPTX,
XLSX, ZIP and MP3. The stdin request-isolation checks passed.

**The task did not complete.** Sol built a chain of six delegates and one act
frame, with the same broad goal at every level. It removed one tool type per
delegation until the act frame held only `list_directory`. The kind and authority
rules held, but the model did not turn the broad question into distinct child
goals.

| Measure | Result |
|---|---:|
| Agent frames / maximum agent depth | 7 / 7 |
| Delegates / act frames | 6 / 1 |
| Logical model asks with responses | 30 |
| Tool invocations | 24, all `list_directory` |
| Directories listed | 3 |
| Unique entry paths returned | 2,115 |
| Content reads by the experimental model | 0 |
| Rejected steps / tool errors | 0 / 0 |
| Model-initiated give-ups | 0 |
| System give-ups at the phase bound | 3 |
| Root outcome | harness-error; no synthesis |

The listing child paged through all 2,111 top-level entries in 22 calls, then
listed two subdirectories. At its unchanged 24-transition bound it stopped;
`child-harness-error` propagated through all six waiting delegates. On each
system give-up it received assertion capability, but continued listing. No
delegate reached its own assertion phase. There was no model claim of `done`
or `failed`, and no project/activity report was produced.

One provider-capacity interruption occurred after 21 returned model steps and
before the next reply (`run-1`; 22 provider attempts). `run-2` replayed those exact
steps and tool results, then made nine new asks. The replayed event prefix is
identical to the original trace. Resume verifies the same spec, model, prompts,
engine, readers and provider files; it does not re-execute earlier tools or
rewrite decisions. The logical trace contains 30 answered asks; the two attempts
together made 31 provider requests including the capacity failure.

Private artifacts are in `/private/tmp/skyra-experiment70-20261124-1/run-1` and
`run-2`. `results.json` contains only non-content metrics. Both traces pass the
invariant audit inherited from 69. All four prompts passed request-isolation
checks through the stdin transport.

**Interpretation:** structural narrowing is not sufficient to induce useful task
decomposition on this broad spec. This is one run, not an estimate of reliability.
The 100-entry listing pages also consumed nearly the entire per-frame budget
before any analysis, exposing an interaction between dataset size, tool
pagination, and the unchanged bounds. Raising a bound could permit more browsing,
but would not by itself demonstrate better goal decomposition. We have not changed
the prompts, spec, paging size or bounds to turn this result into a success.
