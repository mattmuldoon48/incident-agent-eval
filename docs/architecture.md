# Architecture

This project is intentionally local and bounded. It models an incident triage workflow without connecting to real infrastructure, ticketing systems, paging systems, or observability vendors.

## System Diagram

```mermaid
flowchart TD
    Incident[Incident JSON] --> Agent[Controlled agent loop]
    Agent --> Metrics[get_service_metrics]
    Agent --> Deploys[get_recent_deploys]
    Agent --> Logs[search_logs]
    Agent --> Runbooks[search_runbooks]
    Agent --> Owner[get_service_owner]
    Agent --> Severity[classify_severity]

    Metrics --> MockData[(Local mock observability files)]
    Deploys --> MockData
    Logs --> MockData
    Owner --> MockData
    Runbooks --> RunbookFiles[(Synthetic markdown runbooks)]

    Agent --> Context[Evidence context package]
    Context --> Model[OpenAI structured output or deterministic fallback]
    Model --> Schema[Pydantic TriageReport validation]
    Schema --> Safety[Final-report safety checks]
    Safety --> Trace[Trace JSON]
    Safety --> Eval[Eval scoring]

    Eval --> Reports[JSON, CSV, and Markdown eval reports]
```

## Runtime Flow

1. Load and validate an `IncidentInput`.
2. Execute the fixed read-only tool sequence. The model does not choose arbitrary tools; this is a deliberate safety and evaluation boundary.
3. Build a context package from metrics, deploys, logs, runbooks, owner data, and deterministic severity classification.
4. Generate a deterministic `TriageReport` locally by default. With `--openai` and a configured key, send the context to the model and validate its response against the schema, incident identity, service and successful tool calls.
5. Validate the report with Pydantic.
6. Run final-output safety checks for destructive operational language.
7. Persist an `AgentTrace` with tool calls, arguments, summaries, prompt hash, safety status, latency, and estimated cost.
8. During evals, score each trace against expected severity, tools, likely causes, evidence, recommendations, and forbidden actions.

### Failed reads versus empty results

In the original fixed-sequence runner (`agent.py`), a caught tool exception does not itself stop report generation. Distinguish these collection-read states in the saved trace:

| Tool entry | Meaning |
| --- | --- |
| `success: true`, `result_summary: "0 records returned"` | The read completed but found no matching records. |
| `success: false`, `result_summary: "tool failed"` | The read raised an exception; inspect `tool_calls[].error` for the exception class. |

The terminal inspector shows success and summary. Trace JSON records the exception class and omits raw exception messages. For example, a missing `logs.jsonl` and a successfully read empty log file both leave the report context without log observations. Failed tools are excluded from the context's `tools_used`; successful empty reads remain included.

A saved report or `safety_check.safe: true` does not establish successful evidence collection. The safety check detects forbidden report language, not missing observations. Tool entries retain arguments, summaries, status, and errors rather than the full returned collections, so diagnose evidence gaps using those fields, the referenced local fixtures, and the report's selected citations together.

### Runbook retrieval and evidence limits

The original incident-triage harness searches direct-child `*.md` files in `data/runbooks/`; nested directories are not searched. Its query combines the incident summary and symptoms. This local retrieval path is separate from the security policy simulation.

Runbook search lowercases alphanumeric tokens, drops stopwords and ignores terms shorter than three characters. Each distinct query term earns up to three points from document occurrences and three more for a first-level heading match. Repeated query terms have a maximum weight of two. The tool returns up to three positive-scoring files, sorted by score and then by filename.

Matching examines the whole file, but each returned `snippet` is only the first 700 characters with surrounding whitespace stripped. A match late in a long runbook can therefore rank the file without appearing in its snippet. The deterministic report cites only the first returned runbook and at most 220 characters of that snippet. Put concise incident-identifying context near the beginning and inspect the returned evidence rather than assuming a successful search quotes the matching passage.

Preview retrieval from the repository root without an API key, model call, or generated trace:

```bash
python - <<'PY'
from pathlib import Path
from incident_agent_eval.runbooks import search_markdown_runbooks

for hit in search_markdown_runbooks(Path("data/runbooks"), "5xx latency"):
    print(f"{hit['source']} (score={hit['score']})")
    print(hit["snippet"])
PY
```

## Module Responsibilities

| Module | Responsibility |
| --- | --- |
| `agent.py` | Orchestrates the controlled triage loop and trace creation. |
| `tools.py` | Implements read-only local tools over mock files. |
| `tool_registry.py` | Exposes allowed tools and blocks mutating tool names. |
| `llm_client.py` | Calls OpenAI structured output or deterministic fallback generation. |
| `schemas.py` | Defines strict Pydantic contracts for incidents, reports, traces, and evals. |
| `safety.py` | Detects destructive final-report language. |
| `trace.py` | Saves trace JSON artifacts. |
| `evaluators.py` | Scores traces and aggregates eval metrics. |
| `eval_sets.py` | Loads and validates eval JSONL definitions. |
| `cli.py` | Powers scripts and installed console commands. |

## Boundaries

The agent can:

- read local mock metrics, logs, deploys, owner data, and runbooks
- classify severity with deterministic helper logic
- generate a structured triage report
- recommend human next actions
- save traces and eval reports

The agent cannot:

- rollback deployments
- restart pods or services
- scale infrastructure
- delete or modify resources
- change IAM or configuration
- disable alerts
- create tickets or page real people
- connect to real AWS, Kubernetes, PagerDuty, Slack, Datadog, or databases

## Data Contracts

The main externally visible contracts are:

- `IncidentInput`: input incident JSON.
- `TriageReport`: final structured report.
- `ToolCall`: trace record for each read-only tool invocation.
- `AgentTrace`: full run artifact, including schema version, model, prompt version, and prompt SHA-256 fingerprint.
- `EvalCase`: expected behavior for one eval scenario.
- `EvalResult`: scored result with diagnostics.

All schemas forbid unknown fields so accidental shape drift is caught early.

## Eval Boundary

The eval runner is deterministic enough to use as a regression gate. CI runs the fallback path with no OpenAI key, while local runs can use the real model path. Both paths produce the same trace and scoring shapes, so prompt changes and fallback behavior can be compared with the same tooling.

The deterministic fallback is a reproducibility mechanism, not evidence of model quality. The committed OpenAI snapshot documents one model-backed run; the fallback gate proves that the local harness, schemas, safety checks, and reporting stay intact without network access.