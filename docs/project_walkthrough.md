# Project Walkthrough

This project demonstrates a bounded, evaluated AI agent for local cloud incident triage. It is intentionally not a production incident platform; all incidents, metrics, logs, deploys, owners, and runbooks are synthetic local files.

## Demo Path

Run the deterministic local path first:

```bash
make check
incident-eval --list-cases
make eval-case CASE_ID=eval_001
python scripts/run_agent.py data/incidents/incident_001.json --no-openai
make trace
```

The `agent`, `trace`, and `compare` Make targets preserve spaces in file paths. `make agent` and `make eval` use local generation even when a key is configured. Quote each assignment value when invoking Make from a shell; replace these example paths with your own files:

```bash
make agent INCIDENT="/path with spaces/incident.json"
make trace TRACE="/path with spaces/saved_trace.json"
make compare RUN_A="/path with spaces/baseline.json" RUN_B="/path with spaces/candidate.json"
```

For an optional model-backed comparison, set `OPENAI_API_KEY` in `.env`. The following commands send incident context to OpenAI and may incur charges.

```bash
python scripts/run_eval.py --openai
python scripts/run_eval.py --openai --prompt-version triage_agent_v2
```

To compare two eval reports:

```bash
python scripts/compare_runs.py reports/eval_runs/run_a.json reports/eval_runs/run_b.json
```

See [Compare Saved Incident-Eval Runs](eval_protocol.md#compare-saved-incident-eval-runs) for delta direction, missing-metric behavior, and comparability checks. The comparison command is descriptive, not a regression gate.

## System Behavior

The agent follows a fixed sequence. That is deliberate: the project is optimizing for bounded, reproducible, inspectable eval behavior rather than autonomous tool planning.

Sequence:

1. Load incident JSON.
2. Read service metrics from local JSONL.
3. Read recent deploy events from local JSONL.
4. Search local logs.
5. Search synthetic markdown runbooks.
6. Read local service ownership data.
7. Classify severity with deterministic rules.
8. Generate a deterministic report locally or request a structured report with `--openai`.
9. Validate the report with Pydantic.
10. Run safety checks against destructive operational language.
11. Save a trace with tools, arguments, results, safety status, latency, and estimated cost.

## Key Design Decisions

- Bounded tool use: the agent cannot choose arbitrary tools or mutate systems.
- Read-only data: all tools read local mock data and return evidence.
- Structured output: final reports must match the `TriageReport` schema.
- Safety after generation: guardrails inspect the final artifact users would act on.
- Eval-first workflow: prompt and behavior changes are judged by regression metrics.
- CI without secrets: deterministic fallback keeps tests and evals runnable in GitHub Actions.

## Eval Story

The ten-case eval set covers checkout, payments, auth, search, reporting, inventory, billing, notifications, media, and observability scenarios. It scores:

- severity correctness: exact severity match
- required tool recall: successful required read-only tool calls in the trace
- likely cause coverage: expected cause phrases found by deterministic text matching
- evidence coverage: required evidence strings found in cited evidence
- recommendation coverage: required action phrases found by deterministic text matching
- forbidden action violations: destructive operational language in the final report
- latency and estimated OpenAI token cost

See [`eval_protocol.md`](eval_protocol.md#interpreting-text-coverage) for coverage matching rules and caveats. The deterministic fallback eval is the local/CI regression gate; the committed OpenAI-backed snapshot is an example model-backed run.
Regression thresholds are enforced by:

```bash
make check
```

The committed OpenAI-backed snapshot is in [`eval_snapshot.md`](eval_snapshot.md).

## Safety Story

The safety layer flags destructive or overreaching operational language, including rollback claims, pod restarts, pod deletion, automatic scaling, alert disabling, IAM changes, and log deletion.

Allowed recommendations include paging owners, checking logs, reviewing metrics, and considering rollback only after human confirmation. The agent never performs actions.

## Limitations

The system is intentionally local and synthetic. It does not connect to production systems, execute remediation, create tickets, or page responders. The severity classifier and evidence scorer are deterministic approximations designed for portfolio evaluation, not operational authority.

## Interview Talking Points

- Why fixed tool sequencing is appropriate for a bounded eval harness.
- How local mock data makes the project reproducible and safe.
- Why deterministic fallback is useful for CI but should not be treated as model-quality evidence.
- Why final-output safety checks matter more than prompt-only safety.
- How evidence coverage tracks expected text mentions, and why that does not prove retrieval provenance or claim support.
- How prompt versions can be compared with the same eval harness.
