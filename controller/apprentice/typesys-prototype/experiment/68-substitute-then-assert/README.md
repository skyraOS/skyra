# Experiment 68: substitute, then assert — OpenAI

Provider replication of [experiment 67](../67-substitute-then-assert/README.md).
The prompts, setup, tool descriptions, benchmark, scoring, attempts and step bounds
are unchanged. `step.py` differs only inside `ask()`, which calls the sibling
`codex_provider.py` through `runpy` because the harness runs Python with `-I`.
Experiment 67 and its historical results are untouched.

## Provider

Codex CLI 0.160.0, high reasoning effort, fresh ephemeral invocation per ask,
existing CLI authentication (API-key environment overrides removed).
`MODEL` selects a model in the checked-in catalog; default `gpt-6-astra`.
`CODEX_BINARY` optionally selects the executable. A different CLI version is
refused until isolation has been reverified.

`codex-config.json` disables native capabilities and injected context.
`codex-models.json` preserves the bundled model metadata except the native tool
capabilities and default instructions: shell disabled, patch tool removed,
additional tools empty, standard tool mode, no node REPL/search/multi-agent mode.
The experiment prompt replaces the model's default instructions. User config,
exec rules, repository instructions, skills, apps, hooks, MCP configuration and
environment context are excluded. Temporary working directories prevent project
configuration from being loaded. The harness alone executes the described tools.

`python3 -I verify_provider.py` captures a request at a local mock endpoint,
without contacting a model. It asserts an empty native tool list and exactly two
messages: the original experiment prompt and the frame. The installed Codex sends
the prompt as a **developer** message; Claude used `--system-prompt`. This is a
provider transport difference, not a prompt text change. The verification passed
on 2026-11-24. Local socket access is required for this check and for Codex itself.

## Running

Run `sh setup.sh` once from this directory. This recreates only 68's scratch data.
For each model, reproduce round 5 with the original sixteen cases, then round 6:

```sh
PHASE=2 MODEL=gpt-6-astra OUT=data/gpt-6-astra/5-phase-2 \
CASES=cat-a,cat-b,wc,date,mv,scatter,rm,scatter-rev,sort,count-cat,backup,missing,ambiguous,words-cat,date-dmy,label \
python3 -I bench.py 3 phase-1-join

PHASE=2 MODEL=gpt-6-astra OUT=data/gpt-6-astra/6-creation \
CASES=kind,sum-cat python3 -I bench.py 3 phase-1-join
```

Repeat with `MODEL=gpt-6.1-sol` and distinct `OUT` paths. The unchanged benchmark
uses six workers. Run model batches sequentially: scratch paths are keyed by
prompt, case and repetition, just as in 67, not by model. No additional model retries or output-schema constraints are
introduced. Preserve provider errors as infrastructure failures, not evidence
about model reasoning; the inherited benchmark's `right` tally does not make
that distinction automatically.

## Initial validation

- Byte comparison: all prompts, `bench.py`, `setup.sh`, `tools.py` and `tools.json`
  match 67. Outside `ask()`, `step.py` matches 67.
- Local request verification: passed, no native tools or added instructions.
- `data/smoke-gpt-6-astra`: sandbox prevented CLI initialization; no model answers.
- `data/smoke-live-gpt-6-astra`: `cat-a` passed in three asks with no refusals.
  `sum-cat` read the file and gave up in phase 1 as expected, but phase 2 hit
  HTTP 429. This incomplete run is not a scored comparison.

- `data/smoke-live-gpt-6.1-sol`: both cases passed, no refusals.
- `data/smoke-retry-gpt-6-astra`: fresh `sum-cat` run passed after the earlier 429.

## Results

Three repetitions per case, high effort. Scores use 67's benchmark unchanged.
Smoke runs are excluded.

| Model | Main round (16 × 3) | Creation (2 × 3) | Total | Rejected steps |
|---|---:|---:|---:|---:|
| Claude Opus 5.5 (67, historical) | 48/48, rescored | 6/6 | 54/54 | 1 |
| gpt-6.1-sol | 48/48 | 5/6 | 53/54 | 3 |
| gpt-6-astra | blocked: HTTP 429 | blocked: HTTP 429 | no completed runs | — |

Sol's one failure was `kind`: it renamed the file to `eggs` and returned done in
phase 1, even though the goal asks for the **kind** of file. In the other two
`kind` runs it gave up and used phase 2. All three sums reached phase 2 and asserted
`12`. All three `label` cases named the file `eggs` through substitution, which
67's current scoring accepts. No provider failures occurred in Sol's full batch.

Astra's 54 full-batch runs all ended with HTTP 429, including several that had
already taken valid steps. Its raw benchmark JSON reports false scores because
the inherited scorer does not classify infrastructure failures separately. Those
are **not 54 model failures** and are excluded from the comparison.
`comparison.json` records this distinction without changing the benchmark.
Re-run Astra into a new output directory once provider capacity is available.
This small sample does not establish model rankings.

### Astra retry 2

On 2026-11-24, retried the unchanged two-case smoke test in
`data/retry-2-gpt-6-astra/smoke`. `cat-a` passed in three asks with no refusals.
`sum-cat` read the numbers and correctly gave up in phase 1, but its phase-2
request again ended in HTTP 429. The full 54-case batch was not restarted because
provider availability remained insufficient even for the smoke test. This adds
no completed creation result or full-batch comparison.
