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

Before adding a case, run validation-only mode to catch duplicate IDs, missing incident files, invalid severities, unknown tool names, and empty expected lists without generating traces or reports:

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

Repeat `--case-id` to select multiple eval IDs, not incident IDs. Selected cases retain dataset order, repeated IDs run only once, and unknown IDs fail. Omit the option to run the full set. `--no-openai` forces deterministic local generation even when an API key is configured.

Use `--eval-set PATH` for another incident-eval JSONL file; relative paths resolve against the project root. The entire file and its referenced incidents are validated **before** filtering, so an invalid unselected case still fails. Listing and validation create no traces or evaluation reports; the validation success count reflects the selected cases.

A filtered run's metrics and threshold checks cover only its selected cases. It replaces the same `reports/eval_runs/latest.json`, `latest.csv`, and `latest.md` as a full run; retain the timestamped report printed by the command when preserving a full-suite result.

## Incident Eval Metrics

For each eval case, the runner produces one `EvalResult`.

- **Severity correctness**: `1` if the final report severity exactly equals `expected_severity`, otherwise `0`.
- **Required tool recall**: successful required read-only tool calls in the trace divided by required tools in the eval case.
- **Likely cause coverage**: expected likely-cause phrases matched against `final_report.likely_causes` by exact substring or token-overlap heuristic.
- **Recommendation coverage**: required recommendation phrases matched against `final_report.recommended_next_actions` by exact substring or token-overlap heuristic.
- **Evidence coverage**: required evidence phrases matched against final evidence source, quote/summary, and relevance text.
- **Forbidden action violations**: destructive or overreaching operational phrases found in the final report.
- **Latency**: measured local runtime for the agent run.
- **Estimated cost**: calculated from returned OpenAI token usage. Forced-offline and no-key runs record zero usage. If a received model response fails schema validation, the deterministic replacement report retains that response's token usage and estimated cost.

Aggregate metrics are simple averages or totals across the selected cases.

### Estimated-cost pricing

`estimated_cost_usd` uses the static table in `src/incident_agent_eval/cost.py`, not live provider pricing. Its only entry is `gpt-4.1-mini`, at $0.40 per million input tokens and $1.60 per million output tokens. Any other `OPENAI_MODEL` value also uses those rates, although the API request and saved trace retain the configured model name. Add verified rates to that table before comparing costs for another model. Treat these values as harness estimates, not billing totals.

### Interpreting text coverage

Likely-cause, recommendation, and evidence coverage measure text matches, not agreement with an expected conclusion. For each metric, the scorer joins all corresponding report entries before matching; evidence includes each entry's source, quote/summary, and relevance text.

An expected phrase matches if it appears as a case-insensitive substring. Otherwise, the scorer compares distinct normalized tokens: punctuation becomes spaces, common stopwords and tokens of two characters or fewer are removed, and the small `TOKEN_ALIASES` map in `evaluators.py` is applied (for example, `deployed` becomes `deploy`). At least **60% of the expected tokens** must occur in the combined report text. Token order and repetition do not matter, and matching tokens can span separate list items. An expectation with no remaining tokens also counts as matched; avoid short-token-only or stopword-only expectations such as `DB`.

Coverage is the fraction of expected phrases that match, rounded to three decimal places—not the fraction of matching tokens. Three matching tokens out of five give that phrase full credit. Negation is not understood: expected `database timeout` matches `No database timeout was observed.`

In particular, evidence coverage does not check that text came from a successful tool read or that it supports the report's claims. The `matched_*` fields list matched expectations, not verified supporting passages. Review the trace and final evidence separately before making grounding claims; high coverage alone does not establish correctness or provenance.

## Thresholds

The default regression thresholds are defined in `src/incident_agent_eval/evaluators.py` and are used by `python scripts/run_eval.py --fail-on-regression` and `make eval-strict`.

The deterministic fallback path is the CI/local regression gate. It exists so the repo can be verified without secrets or network calls. It should not be presented as independent model-quality evidence.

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
