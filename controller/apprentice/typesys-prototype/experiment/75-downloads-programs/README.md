# 75 — Agentic programs on Downloads, a 500-entry snapshot

Date: 2026-11-25. [74](../74-delegate-programs/README.md)'s engine (72's, with
agentic programs in both kinds of frame) on
[72](../72-downloads-decomposition/README.md)'s Downloads task: the same spec,
the seven read-only readers, k=1, the 128-ask bound, fresh calls. Library
act-0.5. The toy cases charged decomposition without paying for it; Downloads
has listings to page, long documents, and files of many kinds, each with its
own reader.

## The snapshot

72's frozen snapshot has 2,111 root entries (1,881 files, 230 folders; 6,256
files in the tree). To cut asks while keeping the mix, `subset.py` draws 500
root entries in proportion by kind (a root file's extension, or folder), at
least one of each of the 43 kinds, folders only from those holding at most 100
files, seed 75: 682 files in all, 50 folders. Files are hard links, inside the
subset's own root, with a filtered manifest. Private, outside the repository:
`/private/tmp/skyra-experiment75-20261125-1/`. Not comparable to 72's runs
entry for entry; comparable in shape.

## Changes from 74

- `readers.py`, `snapshot.py`, `run.py`, `spec.template.json` from 72.
  `run.py` records `programs`, the library version and `skyra-act`'s hash in
  the manifest, and a resume refuses if they changed. Replay is `replayer()`;
  a program replays as it ran, since `skyra-act` is deterministic given its
  arrivals and its calls are ordinary act events (tested: a trace cut halfway
  replays, goes live, and ends with the whole run's events).
- **Library act-0.5: `while` loops.** Starlark disallows them by default, as
  it does top-level reassignment; a program pages with `while r.cursor:`. A
  loop is bounded as any is, by the 32-call cap and the step bound. Offline,
  one canned program paged the subset's root in five calls, 29.5KB of frame;
  72's run 2 spent 22 asks paging its 2,111-entry root, to 112KB.

Run: `PROVIDER=codex MODEL=gpt-6.1-sol python3 -I run.py SNAPSHOT --out DIR`.

## Run 1

Sol, 2026-11-25, `run-1` beside the snapshot. Stopped at the refusal bound
after **26 asks**, in six minutes: 10 frames to depth 5, 100 tool calls (99
from 12 programs), 8 refusals, no result.

**Pagination is gone as a cost.** Frame 4, an act frame holding
`list_directory`, wrote a breadth-first walk of the whole tree: a queue of
folders found by type, each listing paged by cursor. Its first program met the
32-call cap, and the calls stood; the next two continued from what was held
and finished, 82 listing calls in four asks, and returned a 77-answer, 46KB
inventory. 72's run 2 spent 42 asks paging one root.

**The split is by reader.** Frame 2 (the first requested output, "likely
projects or activities") split, after the inventory came back, into frame 5
(`list_directory`, `read_text`, `read_archive`: "Likely projects") and frame 7
(`file_metadata`, `read_pdf`, `read_office`: "activities"). Frame 5 cut one
leaf goal per file from the inventory, by step, as Opus did in 72
(`$1.context.details[2] / "skyra-design.md"`). Frame 7's program delegated one
`read_office` child with seven `.docx`/`.xlsx` names, each a `words(...)` of
the inventory: security policies, a risk assessment, DR tabletop exercises, a
résumé, a SOC 2 controls sheet. That child, frame 10, read all seven in one
program, then paged the four long ones by cursor in a second: 18 calls in two
asks.

**Still as in 72:** a chain of delegate frames restating fragments of the goal
to reach one tool (frame 2 → 3 "supporting file paths" → 4 "file paths").

**What stopped it: a leaf cannot name its file.** Frame 10 tried six times to
return excerpts, each paired with the file it came from. The file names
reached it as details, from its parent: received, not arrived, so the checker
refuses them as answers (`$87 is not a part of what arrived`), and an
arrival from `read_office` (`exit`, `stdout`, `stderr`, `cursor`) does not say
which file it read. The other attempts were a multi-line `words()` match, a
whole record as an answer, and a detail used as a goal part. At the sixth,
72's engine ends the run (`refusal-bound`), whatever frame it is in. 74's
toy children met the same rule (`$4 is not a part of what arrived`) and
worked around it; with seven files and excerpts from each, this one could not.

## After run 1

Two changes; the refusal bound stays, since where runs stick is what we study.

- **An arrival holds its call.** The engine adds `.argv`, the tool's name and
  arguments, to every tool arrival (`Runner.arrived`), so a file a leaf was
  given by name is a part of what arrived, and can be an answer:
  `done(r.stdout, c.goal, r.argv[1])`. The act prompts say so; library act-0.6
  names `.argv` in its section. A change to the frame 72 did not have.
- **A run stopped by a refusal bound resumes at that turn.**
  `run.py --resume DIR` replays every recorded ask and call before the turn
  that met the bound (`resume_point`), hashes matching, and asks that frame
  afresh from attempt 1; after a provider error it replays everything, as in
  72. The manifest records `resumed_after`. Run 1 cannot be resumed, since
  the engine changed; its cut would keep 20 of 26 asks and all 100 calls.

Tested offline: a leaf citing `r.argv[1]`, and a toy run stopped by a
child's refusal bound that resumes with every earlier ask replayed and ends
right.

## Run 2

Sol, act-0.6, 2026-11-25, `run-2`. Stopped at the **run bound, 128 asks**,
with no result at the root: 27 frames to depth 5, 114 tool calls (102 in 45
programs), 31 refusals, 10 duplicate calls, 14 sleeps, no check-ins.

**The readers were used.** 34 `read_pdf`, 31 `read_archive`, 27 `read_text`,
15 `read_office`; 6 listing calls (run 1: 82). 26 asks cited `.argv`.

**Structure.** Root → frame 2 ("likely projects or activities") → a listing
leaf, a projects branch (frame 4: list, text, archive) and an activities branch
(frame 6: metadata, PDF, Office). The activities branch finished: one PDF leaf
and one Office leaf, 7 asks each. The projects branch cut one child per item of
the inventory (a design note, a mock database, a security vendor, a pitch deck,
a GarageBand project, a notebook, a UML diagram), several split again by reader
into text and archive leaves. 21 frames returned `done`; the projects branch
was still open at the bound, so frames 2 and 1 never finished.

**The friction is the return.** Leaves took 4–7 asks for 1–3 calls: reading
took one program, saying what was read took the rest. Of 31 refusals, 17 were
`item` and 9 `whole`:

- **A whole arrival as evidence or answer** (`whole`):
  `done(held(20), g, held(4).stdout, ...)`. The natural citation, "this call
  shows it", is a record; the checker takes only text.
- **A received part joined to an arrived one** (`item`): `$4+$64`, a path from
  the details joined to an excerpt, or a child-return part joined to the
  parent's own received context. `.argv` makes the path arrive, but the model
  still reached for the copy it was given.
- **Wide returns.** Leaves returned 10–20 pairs at once, a structured result
  (file → excerpts) spelled out as flat goal-part and answer pairs, and one
  bad pair refuses the whole return.

**And the bound.** 128 asks is too few for this tree; at 4–7 asks a leaf, the
projects branch alone used most of them.

## Run 3: Opus

`claude-opus-5-5` through the `claude` CLI, act-0.6, the same engine, spec and
snapshot, `run-3-opus`. Stopped at a **provider error after 51 asks**, so it
can be resumed (`--resume`, everything replayed). To that point: 14 frames to
depth 6, 93 tool calls (86 in 15 programs), **3 refusals** (Sol's run 2: 31),
15 duplicate calls, 10 returns `done`, 15 asks citing `.argv`. Readers: 35
`read_text`, 35 `read_office`, 18 `read_pdf`, 5 listing. Opus split by reader
too, and deeper: delegate frames restated goal fragments for four levels
("its contents" → "contents"; "Likely projects or activities" → "projects or
activities") before leaves of one reader each. One text leaf took 17 asks.
Not yet compared in detail with run 2.

## Run 3b: Opus, resumed

`run-3b-opus`, 2026-11-26: run 3 resumed with `--resume`. This was the first
real use of the resume. It replayed 50 recorded asks, hashes matching, and
asked afresh from the one that met the provider error. It stopped at the
**refusal bound after 83 asks** (33 new), with no result at the root: 21
frames to depth 6, 127 tool calls (115 in 26 programs), 16 refusals (13 since
the cut), 15 frames returned `done`. Readers: 55 `read_text`, 38
`read_office`, 29 `read_pdf`, 5 listing.

**Structure.** Frame 5 ("summarize the projects or activities") cut two
children: frame 6 ("Likely projects or activities, with supporting file paths
and brief evidence"), which finished, and frame 19 ("Uncertainties and
alternative explanations"). Under frame 6, goal fragments were restated again
before reaching leaves of one reader each (7 → 8, 9, 10; 11 → 12, 13, 14;
15 → 16, 17, 18). Frame 19 split its goal by words ("Uncertainties",
"alternative explanations"). Frame 20 took the constraint "Identify relevant
evidence you could not inspect." as a goal and delegated it once per reader.
Its PDF child, frame 21, is where the run stopped.

**What stopped it: a file it did not read.** Frame 21 held only
`read_pdf`. Its details already held what it needed, as text from an
earlier frame: `.../Threat X Type II SOC 2 - Dec 04 2025(Request
List).csv/text is not UTF-8; unsupported encoding`. Five times, first as a
step and then as programs that searched the details with `words()`, it
returned the error text as evidence, which is allowed, and the file's name
as the answer. The name was received, not arrived, so the answer was
refused each time (`$4 is not a part of what arrived`). On the sixth
attempt it tried to make the name arrive by calling `read_pdf` on the
`.csv`. The program found no path, called nothing, and ended (`program`),
which met the bound. This is run 1's rule again: a leaf cannot cite a file
by a name it was given. In run 1 the leaf had read the files; here the
file had been read in another frame.

**Paths glued by `+`.** The `+` operator joins parts with `/`, which suits a
directory and a name. Models also used it to gather several answers into
one: frame 21's first detail is fourteen snapshot paths in one string
(`.../Resume.docx/private/tmp/...`). `words()` matches only at word
boundaries, so a path glued to the one before it can't be matched. Frame
21's last program looked up `/private/.../Threat X ....csv`, which comes
straight after `...textClipping`, and got `None`. Nothing refused this. It
just made received text impossible to quote, and it fed into the stop.

**Opus against Sol (run 2).** Both runs came from the same engine and snapshot. Neither got a
result at the root.

| | Sol, run 2 | Opus, run 3 + 3b |
|---|---|---|
| asks | 128 (run bound) | 83 (refusal bound) |
| frames / depth | 27 / 5 | 21 / 6 |
| tool calls (in programs) | 114 (102) | 127 (115) |
| refusals | 31 (17 `item`, 9 `whole`) | 16 (10 `item`, 1 `whole`) |
| frames `done` | 21 | 15 |

Opus was refused about half as often and almost never used a whole arrival
as an answer. Both met the same main rule, `item`. Opus restated goal
fragments in more levels of delegate frames: fragments of the goal, and once a
constraint, became goals. Its leaves cost about as many asks as Sol's, 2–8
asks each, apart from one at 17 (frame 10, `skyra-design.md`, with one
`whole` and one `item` refusal).

**Received parts as answers, counted.** Each refusal `$n is not a part of
what arrived` in runs 2 and 3b was replayed with the checker instrumented,
and `$n` traced through the frame's steps to its root.

| | refusals | root `$1` (received) | a file name or path | that frame had read the file (`.argv` held it) |
|---|---|---|---|---|
| Sol, run 2 | 12 | 12 | 12 (2 of them the snapshot folder, joined to a name) | 8 |
| Opus, run 3 + 3b | 9 | 9 | 8 (5 in frame 21) | 1 |

Every one came from `$1`, and all but one is a file named to say where an
answer came from. The exception is Opus frame 18's answer: its siblings'
answers, glued by `+` and handed down. Sol's other 5 `item` refusals, and Opus's
other 1, were `not a part of the goal`. In 9 cases the name had also arrived,
in the `.argv` of the frame's own call. In the other 12, the file was read
by another frame, or not at all, so nothing in the frame could cite it. Run 1's 3
(frame 10, act-0.5) cannot be replayed, since its `skyra-act` is gone.
Its programs pair or join received names with excerpts in the same way.

Each refusal, by kind. The numbers are requests (asks) in each run's trace.

| kind | Sol, run 2 | Opus, run 3 + 3b |
|---|---|---|
| file name; the frame had read it, so its call's `.argv` held the name | #20 (f8 `M.Scanlon timesheet 12.21.25.pdf`), #27 (f9 `Q2 2026 DR Tabletop Exercise (1).docx`), #71 (f13 `StartupDB_MockData_Full_Final.docx`), #82, #83 (f18 `RoonCyber Type II SOC 2 -Replacement Controls.xlsx`), #109, #110 (f23 a `Copy of …` path), #123 (f22 a snapshot path) | #49 (f14 `Michael_Scanlon_Resume (16).pdf`) |
| file name; read in another frame | #38 (f6 `MendixRapidDeveloper-60656.pdf`, read in f8) | #62 (f17 `skyra-design.md`, read in f10, f13, f18); #78–#82 (f21 the ThreatX request-list `.csv`, read in f10, f18) |
| file name; not yet read by this frame | #99 (f23, read in f19; f23 read it at #109) | |
| file name; read by no frame | | #37 (f10 `A_003 ThreatX 2024 Type II SOC 2 (SECURED).pdf`) |
| the snapshot folder, joined to a name | #37 (f6), #103 (f21) | |
| siblings' answers glued by `+` | | #69 (f18) |

A `joined` answer is `$n+$m`; only #82, #83, #99, #109, #110, #123 (Sol)
and #80–#82 (Opus) cite a name alone. Found by the instrumented replay and a
match of each name against every `act` event's `argv` in the trace.

**What the Sol frames were doing.** A child's goal must be text the frame
already holds (`frame.py`, delegate); nothing new is written. Sol's goals are
of three kinds: a cut of the parent's goal ("Likely projects", "activities",
"supporting file paths"), which is the question; a name from a listing
("code", "RoonCyber", a file), which is the subject; or a cut of text a read
returned ("Schema + Wage Constraint", "TokenMentor Arc"). Inferred from each
frame's goal, details, tools and calls (run 2):

| frame | goal | doing |
|---|---|---|
| 2 | "Likely projects or activities, with supporting file paths and brief evidence." | the root's task, less "summarize" and "say what is unclear"; never returned |
| 3 | "supporting file paths" | listed the snapshot, 5 pages |
| 4 | "Likely projects" | the text and archive files, one child per file or group; never returned |
| 5 | "skyra-design.md" | read the Skyra design doc |
| 6 | "activities, with supporting file paths and brief evidence." | the PDF and office documents, split by reader to 8 and 9 |
| 7 | "code" | the `code/` folder |
| 8 | "activities" + 9 PDF names | read every page: timesheet, TokenMentor plan, Mendix certificate, résumé, CS5800 syllabus, Drexel essay, hwk10, SOC-assistant hackathon PRD, ThreatX SOC 2 (33 calls) |
| 9 | "activities" + 9 names | read the office files; also `read_office` on `.md`, `.band`, `.ipynb` |
| 10 | "supporting file paths" + "code" | listed `code/` |
| 11 | "StartupDB_MockData_Full_Final.docx" | what the StartupDB doc is |
| 12 | "Likely projects" + the `code/` listing | read the 9 files: an APA/MLA citation exercise, OO and not, Python and Java |
| 13 | "Likely projects" + StartupDB | opened the docx as an archive; its title |
| 14 | "scyra (1).md" | read the earlier "Jarvis" architecture note |
| 15 | "RoonCyber" | the RoonCyber files: SOC 2 controls, policies, risk assessment, diagram |
| 16 | "Likely projects" + RoonCyber | `read_archive` on all five (only the docx and xlsx are archives) |
| 17 | "Copy of V1 TokenMentor Arc" | the TokenMentor diagram and what goes with it |
| 18 | "Likely projects" + RoonCyber | the same five by `read_text`, and the ThreatX `.csv` |
| 19 | "TokenMentor Arc" | the diagram, the plan PDF (by `read_text`), the `2023-03-31` JSON |
| 20 | "My Song 9.band" | a GarageBand project; never returned |
| 21 | "supporting file paths" + the `.band` | listed the package; read its plists and `projectData` |
| 22 | "Schema + Wage Constraint" | the whole StartupDB XML: schema and `INSERT INTO employee` rows |
| 23 | "TokenMentor Arc" | the compressed drawio, as an archive |
| 24 | "Automatida_project_lab.ipynb" | the notebook: pandas on taxi tips, a course lab |
| 25 | "My Song 9.band/Output/metadata.plist" | the metadata: made in iOS GarageBand |
| 26, 27 | "ProjectUML.drawio", the ThreatX `.csv` | open at the run bound |

The same goal names different jobs: "Likely projects" is a survey at 4,
reading code at 12, an archive at 13, RoonCyber at 16 and 18. The job is in
the tool and the details. With the question as the goal and the subject as a
detail (10, 12, 13, 16, 18, 21), the task reads; with a file name alone
(5, 11, 14, 17, 20, 24, 26, 27), the question is gone, and one tool on one
file leaves only "read it". Frame 9's "activities" with nine names gave no
cue which files suit its one reader. No frame gave up; restricting creation
costs descriptive leaves, which is expected.

**Open questions, not changes yet:**

- A frame that is handed the answer to its goal cannot return it. Is a
  received fact ever an answer, for example when it is cited from the
  parent's own arrival, or must the frame always go and read it again?
- `+` means both "join a path" and "gather answers". Should gathering
  several answers have its own form, so a list stays a list?
- When a constraint becomes a goal, as "Identify relevant evidence you
  could not inspect." did, it sends a leaf off without anything to read.
  Is that a gap in how delegate frames cut goals, or just this spec's
  wording?
