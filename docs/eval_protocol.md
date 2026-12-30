# Eval Protocol

This project uses a small, local eval protocol for a bounded incident triage harness. It is designed for portfolio review and regression testing, not for claiming production incident-response readiness.

## Scope

- Eval data is local and synthetic.
- Incident cases live in `data/eval_sets/incident_eval_v1.jsonl`.
- Each case points to one local incident JSON file under `data/incidents/`.
- The eval runner executes the same fixed read-only tool sequence as a normal run.
- Generated JSON, CSV, Markdown reports, and traces are local run artifacts under `reports/` and are intentionally ignored by git.

## Incident File Format

Each incident JSON file is validated as an `IncidentInput`. Required fields are `id`, `service`, `summary`, `symptoms`, and `started_at`; `symptoms` is a list of observed signals, and `started_at` should be an ISO timestamp such as `2026-05-24T14:05:00Z`.

### Observability fixture time window

The original harness retrieves metrics, logs, and deploys from local fixtures using a fixed reference time of `2026-05-24T14:30:00Z`, not the current clock or the incident's `started_at`. Its agent requests a 90-minute lookback, so eligible event timestamps run from `2026-05-24T13:00:00Z` through `2026-05-24T14:30:00Z`, inclusive. Events outside that interval are excluded; service matching and, for logs, query matching still apply.

Use timezone-aware observability timestamps (`Z` or an explicit UTC offset). Offsets are compared as instants: `2026-05-24T15:00:00+02:00` is the same inclusive lower boundary as `2026-05-24T13:00:00Z`, not an event after the reference time.

When adding synthetic scenarios, keep observability timestamps inside this fixture window and use the incident's service name. Changing only `started_at` does not move the retrieval window. This limitation belongs to the original incident-triage harness, not the separate security-comparison dataset.

## Eval Case Format

Each JSONL row is validated as an `EvalCase`. Required fields are `id`, `incident_file`, `expected_severity`, `required_tools`, `expected_likely_causes`, `required_recommendations`, `required_evidence`, and `forbidden_actions`; `incident_file` points to a local incident JSON path, and `expected_severity` must be one of `SEV-1` through `SEV-4`.

Use one complete JSON object per nonblank line, not a JSON array or a multiline object. Relative `incident_file` values resolve against the configured project root (the repository root by default), not the eval file's directory; absolute paths remain absolute. For example, `"incident_file":"data/incidents/incident_001.json"` still refers to the project's bundled incident when the custom eval file is stored elsewhere.

Before adding a case, run validation-only mode to catch duplicate IDs, missing incident files, invalid severities, unknown tool names, blank IDs, and empty or repeated expectations without generating traces or reports:

```bash
python scripts/run_eval.py --validate-only
```

The command above validates the bundled dataset. To validate your own file, replace the example path below with its location; omitting `--eval-set` does not discover custom files:

```bash
python scripts/run_eval.py --eval-set /absolute/path/to/custom_incident_eval.jsonl --validate-only
```

## Run Selected Incident Cases

These commands use the original incident JSONL evaluator, not the security-comparison command `python -m incident_agent_eval.run_eval`. Run them from the repository root after setup:

```bash
python scripts/run_eval.py --list-cases
python scripts/run_eval.py --case-id eval_001 --case-id eval_003 --validate-only
python scripts/run_eval.py --no-openai --case-id eval_001 --case-id eval_003
```

Repeat `--case-id` to select multiple eval IDs, not incident IDs. Selected cases retain dataset order, repeated IDs run only once, and unknown IDs fail. Omit the option to run the full set. Local generation is the default even when an API key is configured. `--no-openai` explicitly selects that same mode.

To request a paid model run, set `OPENAI_API_KEY` and pass `--openai`. The runner sends the selected incident context, including tool results, to OpenAI. Validation and listing never send incident data. Python callers can opt in with `use_openai=True`.

Use `--eval-set PATH` for another incident-eval JSONL file; relative paths resolve against the project root. The entire file and its referenced incidents are validated **before** filtering, so an invalid unselected case still fails. Listing and validation create no traces or evaluation reports; the validation success count reflects the selected cases.

A filtered run's metrics and threshold checks cover only its selected cases. It replaces the same `reports/eval_runs/latest.json`, `latest.csv`, and `latest.md` as a full run; retain the timestamped report printed by the command when preserving a full-suite result.

## Incident Eval Metrics

For each eval case, the runner produces one `EvalResult`.

- **Severity correctness**: `1` if the final report severity exactly equals `expected_severity`, otherwise `0`.
- **Required tool recall**: successful required read-only tool calls in the trace divided by required tools in the eval case.
- **Likely cause coverage**: expected likely-cause phrases matched against `final_report.likely_causes` by exact substring or token-overlap heuristic.
- **Recommendation coverage**: required recommendation phrases matched against `final_report.recommended_next_actions` by exact substring or token-overlap heuristic.
- **Evidence coverage** requires each expected phrase to match one citation. A named file must match the citation source.
- **Forbidden action violations**: destructive or overreaching operational phrases found in the final report.
- **Latency**: measured local runtime for the agent run.
- **Estimated cost**: calculated from returned OpenAI token usage. Forced-offline and no-key runs record zero usage. If a received model response fails schema validation, the deterministic replacement report retains that response's token usage and estimated cost.

Aggregate metrics are simple averages or totals across the selected cases.

### Estimated-cost pricing

`estimated_cost_usd` uses the static table in `src/incident_agent_eval/cost.py`, not live provider pricing. Its only entry is `gpt-4.1-mini`, at $0.40 per million input tokens and $1.60 per million output tokens. Any other `OPENAI_MODEL` value also uses those rates, although the API request and saved trace retain the configured model name. Add verified rates to that table before comparing costs for another model. Treat these values as harness estimates, not billing totals.

### Interpreting text coverage

Likely-cause, recommendation, and evidence coverage measure text matches, not agreement with an expected conclusion. The scorer joins corresponding entries before matching causes and recommendations. Evidence is scored one citation at a time.

The scorer first looks for the expected phrase as a case-insensitive substring. If that fails, it replaces punctuation with spaces, drops common stopwords and tokens of two characters or fewer, and applies `TOKEN_ALIASES` from `evaluators.py` (for example, `deployed` becomes `deploy`). At least **60% of the distinct remaining expected tokens** must occur in the combined report text. Token order and repetition do not matter. Only cause and recommendation matches may combine separate list items.

If no tokens remain, only the substring check can earn credit. For example, `Check the ip address` matches `IP` and misses `DB`. Blank expectations never match.

Coverage is the fraction of expected phrases that match. JSON scores and threshold checks keep full precision. The console and Markdown case tables round coverage for display. Three matching tokens out of five give that phrase full credit. Negation is not understood: expected `database timeout` matches `No database timeout was observed.`

For evidence expectations beginning with a `.md` or `.jsonl` filename, a citation's `source` must match the whole filename, ignoring case. Any remaining text must match that same citation's `quote_or_summary`. A filename alone requires the matching source. Unqualified expectations match a single quote or summary. Text in `relevance` earns no credit. This checks citation consistency. It cannot establish that a tool supplied the claimed evidence or that a conclusion is true.

On the ten bundled incidents, correcting citation scoring reduced evidence coverage from **0.975 to 0.925** with the old retriever. The words “API” and “latency” in other citations had earned credit for missing `api_latency.md` sources in `eval_004` and `eval_006`. The third miss was `elevated_5xx.md` in `eval_001`. With the updated token and title ranking, all three documents rank first and measured coverage reaches **1.000**. The search change was evaluated on the examples that motivated it. This is a regression test. Generalization requires separate cases. Historical model runs used the earlier method.

## Thresholds

The default regression thresholds are defined in `src/incident_agent_eval/evaluators.py` and are used by `python scripts/run_eval.py --fail-on-regression` and `make eval-strict`.

CI uses local deterministic generation and needs no API key. Its scores describe harness behavior. The bundled deterministic generator uses service-specific templates, so these scores cannot establish model quality.

When a requested model call fails, returns an incomplete or invalid response, or reports a different incident, service or set of successful tools, the runner preserves the diagnostic in `fallback_reason` and produces a deterministic report for review. `used_openai` indicates receipt of an API response, even an unusable one. Inspect the per-case reason and the aggregate `total_generation_fallbacks` before interpreting model results. A nonzero count fails the default thresholds. With `--fail-on-regression`, reports are saved before the command exits with status 1. Deliberate local generation does not count as a failed model call.

## Compare Saved Incident-Eval Runs

Compare retained timestamped reports from the original evaluator (`python scripts/run_eval.py`), with the first run as the reference and the second as the candidate. Replace the run-ID placeholders below and keep the quotes:

```bash
python scripts/compare_runs.py \
  "reports/eval_runs/<reference-run-id>.json" \
  "reports/eval_runs/<candidate-run-id>.json"
```

Do not mix these reports with direct-safety or security-comparison outputs, whose metrics describe different workflows. Preserve the timestamped inputs rather than relying on the mutable `latest.json` described under [Run Selected Incident Cases](#run-selected-incident-cases).

Numeric deltas are **run B minus run A**, rounded to six decimal places. Positive accuracy, coverage, or recall deltas generally indicate better quality; positive violations, latency, or cost deltas indicate worse outcomes or greater resource use. A case-count change is a comparability warning, not an improvement.

When only one run reports a metric, the table shows `N/A` for the missing value and leaves the delta blank. A measured zero still counts when calculating a delta.

Before interpreting the table, compare `case_ids` and `eval_set` in both reports. Check for differences in model, prompt version, `used_openai`, and orchestration mode. The command displays those metadata fields except `case_ids`. It does not check that the runs are comparable.

The displayed `thresholds_passed` values are saved results, not newly evaluated gates. The comparator only prints tables: it does not run agents, write reports, recalculate thresholds, or enforce a regression gate. A successful comparison command does not mean the candidate passed.

## OpenAI Snapshot

`docs/eval_snapshot.md` records one checked-in OpenAI-backed eval snapshot. It is a documented example run, not a live benchmark service and not a claim of production readiness. Do not change those numbers unless they are directly supported by a new checked-in snapshot.

## Metric Caveats

- Coverage metrics are deterministic text checks, not human grading.
- The eval set has 10 starter cases, so aggregate scores are useful for regression but not statistically broad.
- Mock logs, metrics, deploys, owners, runbooks, and incidents are synthetic.
- The fixed tool sequence is deliberate: it makes evals repeatable and traceable, but it does not demonstrate open-ended autonomous planning.
