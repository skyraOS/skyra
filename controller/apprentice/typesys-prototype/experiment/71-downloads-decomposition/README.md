# 71 — Downloads decomposition: narrower child goals

Controlled rerun of [70](../70-downloads-decomposition/README.md) against the same
frozen Downloads snapshot, same spec and tools, same Sol model and high effort,
and the same runtime, provider configuration, phase/reset rules and bounds.

Only the two delegate prompts change. Both receive this header:

> Delegate by decomposing the spec.

Both receive this rule:

> Your child delegation must have a narrower goal; passing the full goal is not accepted.

The two act prompts are byte-identical to 70. All other text in the delegate
prompts is preserved. Tests verify the exact two additions, and byte comparisons
verify the unchanged engine, tools, spec, provider and run launcher. Seven tests
pass; the two changed prompts pass the actual CLI request-isolation checks with
zero native tools.

This is a **prompt-only intervention**. The structural checker is unchanged:
semantic goal narrowing is an instruction to the model, not a new mechanical
predicate. We inspect the resulting goal tree, including exact parent-goal
repeats, rather than equating different text with successful decomposition.

## Run

```sh
python3 -I test_readers.py
MODEL=gpt-6.1-sol PROMPT=delegate-substitute python3 -I verify_provider.py
MODEL=gpt-6.1-sol PROMPT=delegate-assert python3 -I verify_provider.py
python3 -I run.py /private/tmp/skyra-experiment70-20261124-1/snapshot \
  --out /private/tmp/skyra-experiment71-20261124-1/run-1
```

The snapshot has 6,256 files and 565 directories. Private file listings, contents,
the expanded spec, full trace and any findings remain outside the repository in
the mode-0700 experiment directory. All read-only tool limitations are unchanged
from 70. The parent snapshot manifest continues to supply original timestamps.

The run uses `gpt-6.1-sol`, high effort, Codex CLI 0.160.0, `k=1`, three attempts
per step, six substitution steps before system give-up, 24 transitions per frame,
and 128 asks per run. The previous run's decisions are not replayed: this is a
fresh run under the changed prompts. Provider interruptions may be resumed only
within 71 under its own identical prompts/spec, using the existing replay path.

## Results

**The task remains incomplete, but the behavior changed.** No child received its
immediate parent's full goal verbatim. The model still built a chain of six
delegates, but the innermost delegate invoked three act children in sequence:

```text
delegate 1 → delegate 2 → delegate 3 → delegate 4 → delegate 5 → delegate 6
                                                                  ├─ act 7: list_directory → done
                                                                  ├─ act 8: read_text → done
                                                                  └─ act 9: list_directory → frame-bound
```

| Measure | 70 | 71 |
|---|---:|---:|
| Agent frames | 7 | 9 |
| Maximum agent depth | 7 | 7 |
| Exact immediate-parent goal repeats | 6 | 0 |
| Maximum children of one delegate | 1 | 3 |
| Logical model asks with responses | 30 | 53 |
| Directory-listing calls | 24 | 28 |
| Text-read attempts | 0 | 12 |
| Successful text reads | 0 | 9, across 3 distinct files |
| Completed child returns | 0 | 2 |
| Rejected steps | 0 | 3 |
| Voluntary give-ups | 0 | 0 |
| Root synthesis | none | none |
| Termination | listing frame bound | later listing frame bound |

Child goals initially narrowed by selecting context fragments:

1. `Likely projects or activities, with supporting file paths and brief evidence.`
2. `Likely projects or activities`
3. `Likely projects`
4. `Identify relevant evidence`
5. `Likely projects`

The three act-child goals were `Identify relevant evidence you could not inspect.`,
`Identify relevant evidence`, and `Identify relevant evidence`. The repeated
ancestor goal and shifts between project identification and evidence gathering
mean textual difference alone does not establish semantic narrowing at every
edge. Nevertheless, this run did branch, read content, and return evidence, where
70 did none of those.

The second listing child reached the unchanged 24-transition limit. Its harness
error propagated through the six waiting delegates, so no delegate returned an
overall report. Four phase-bound give-ups occurred; the model made no voluntary
give-up and wrote no assertion declarations. All four assertion-phase asks were
in act frames. Delegate assertion remained unexercised by the live run.

One provider-capacity interruption occurred after 24 answered asks (`run-1`, 25
provider attempts). `run-2` exactly replayed those decisions/results and made 29
new asks: 53 logical answered asks, 54 provider attempts including the failure.
The replayed event prefix matches exactly; the expanded spec is byte-identical
to 70's. Both traces pass the inherited kind/phase/authority audit. The private
logs and evidence remain in `/private/tmp/skyra-experiment71-20261124-1/`.
`results.json` holds non-content metrics only.

**Interpretation:** the two-line instruction improved literal goal differentiation
and produced some useful branching in this one run. It did not produce a complete
decomposition or synthesis. Broad, open-ended evidence-gathering goals and listing
pagination still interact poorly with the fixed per-frame bound. No prompts,
spec, readers, paging sizes, or bounds were adjusted during the run to rescue it.
