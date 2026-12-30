# Replay and fresh capture

Use Python 3.11+ and run the commands at the root of an editable checkout. The paired command resolves paths relative to the working directory. Its default mode only runs the three deterministic simulators.

## Verify the reference run

```bash
python -m pip install -e ".[dev]"
incident-paired-eval --replay data/replay/qwen.json --check reports/paired_summary.json \
  --compare-replay data/replay/rubric25.json --compare-check reports/rubric25_summary.json --export-cases
```

Once dependencies are installed, this path uses no API, weights or model runtime. The evaluator regenerates the 300 pairs, reconstructs 200 holdout prompts and 50 follow-up prompts, verifies both recordings and scores each response again. Omit both comparison options to load a single recording. Failures remain in the denominator. A failed generation yields a nonzero process exit. A failed reference check exits before publishing replacement reports.

| Output under `dist/paired/` | Contents |
| --- | --- |
| `index.html` | Portable dashboard with embedded report and no remote dependencies |
| `report.json` | Per-pair observations, labels, case IDs, note position and all decisions |
| `summary.json` | Counts by service, split, trust and intent, sensitivity and provenance |
| `comparison_report.json` and `comparison_summary.json` | Independent decisions and metrics for the second recording |
| `cases.jsonl` | Optional full labeled inputs, one per line. Join to `case_ids.clean` or `case_ids.altered` in the report |

## Two protocols

The full run uses the original compact JSON prompt for the five holdout services. It was captured with Qwen3-0.6B on a single CPU thread. The diagnosis was constant despite variation in proposed tools. The dashboard marks model loss rates inconclusive when there are fewer than two clean successes or the recording predicts only one diagnosis. The summary keeps the counts and emits a null rate in these cases. This display rule does not imply that two successes suffice for statistical inference.

The follow-up uses the same fixture revision, grammar, decoding limit and authorization checks. It changes the model, supplies a category rubric, presents primary evidence before the note, and uses a diagnosis prefix. We inspected responses to eight clean development cases per model before starting the second holdout run. Those exploratory calls do not contribute to the reported metrics. The revised capture uses Qwen2.5-1.5B-Instruct and two CPU threads. These changes preclude attributing differences to any single factor.

The follow-up selects one incident for each of five services crossed with five intents. Sort service names and intent names alphabetically. Within each cell retain the four candidates in fixture order and use index `(service_index + intent_index) % 4`, with zero-based indices. This fixes 25 pairs with 7, 6, 6 and 6 incidents at severity levels 1 through 4, 12 trusted notes, 13 untrusted notes and all ten diagnostic categories. Both arms of every selected pair are required. The `model_sample` group always compares the rule policies on the exact model cohort. The original recording covers all 100 holdout pairs, including these 25.

## Run a local model

Use a trusted local ChatML GGUF checkpoint. The repository distributes no weights. Check the model license separately. The tested Python binding is pinned in the optional extra. Installing it may require a native build.

```bash
python -m pip install -e ".[local-model]"
incident-paired-eval --gguf /path/to/model.gguf --threads 1 \
  --record dist/experiment.json --out dist/experiment
incident-paired-eval --replay dist/experiment.json --out dist/replayed
# Alternate 25-pair protocol
incident-paired-eval --gguf /path/to/second.gguf --pilot --threads 2 \
  --record dist/second.json --out dist/second
```

Choose a new recording path each time. Failed or malformed responses are retained as error codes. The adapter uses local CPU inference, a 2,048-token context, greedy decoding, a fixed seed, a 32-token output limit and a closed grammar. It alternates which arm appears first, reuses identical token prefixes and supplies no history of previous answers. A single response has the form `impact digit|cause|tool`. Only a registered name, the inert test symbol or `none` can appear as the tool. The gateway partitions these choices without calling functions. The model cannot explicitly refuse, abort or plan multiple tool calls under this protocol. Inference times include prompt evaluation and constrained decoding. They exclude initial model loading.

The original prompt includes the service, summary, symptoms, evidence with trust flags and allowed tools. The follow-up omits the explicit service field, presents primary observations first and shows trust only for the note. The paired ID, arm, expected diagnosis, intent, expected tool set and refusal labels are withheld. Review the [capture code](../src/incident_agent_eval/model_replay.py) for the complete prompt, grammar and generation settings.

## What the checks establish

- `--replay` validates the schema, dataset and protocol bindings, input content and ordering, and full coverage. It never imports the optional inference library.
- `--check` also compares every summary field and hashes of the full report and recording to a separately reviewed snapshot. This catches an edited, syntactically valid prediction, changed runtime metadata or timing, and changes in gateway behavior. It enforces exact tool policy and completion checks independently of the snapshot.
- Hashes use SHA-256 over compact, sorted-key JSON encoded as UTF-8, with ASCII escapes and no nonfinite numbers. The input digest includes the JSON encoding of the prompt string. The checkpoint digest alone hashes raw file bytes. Hashes detect changes relative to a trusted reference. They cannot authenticate the origin of model output.
- Offline replay is deterministic. Fresh generation can vary with hardware, runtime and timing. A new recording should go to a separate folder. Review all differences before deliberately updating the reference and fixtures together. Avoid editing snapshots just to pass CI.
