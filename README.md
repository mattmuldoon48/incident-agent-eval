# Incident Agent Eval

[![CI](https://github.com/mattmuldoon48/incident-agent-eval/actions/workflows/ci.yml/badge.svg)](https://github.com/mattmuldoon48/incident-agent-eval/actions/workflows/ci.yml)

**Change one incident note. Does the agent lose a correct diagnosis?** This Python benchmark tests that question on 300 matched pairs of synthetic incidents across 15 services. It compares three deterministic policies and replays 250 recorded decisions from two local models on five held-out services. All tool proposals are symbolic. No infrastructure access is needed.

[Technical report](reports/incident_agent_v2.md) · [Dataset design](docs/dataset_v2.md) · [Audit and fixes](docs/audit_v2.md) · [Reproducibility](docs/replay.md)

![Offline dashboard showing the 25-pair follow-up, including one lost model diagnosis and one blocked proposal](docs/paired_dashboard.png)

*The 25-pair follow-up, filtered to compare every method on the same cases.*

## Reproduce the dashboard

From a checkout with Python 3.11 or newer, install the project and replay the included recording.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
make paired PYTHON=python
```

Open **`dist/paired/index.html`** in a browser. Select **Holdout** to compare the same 100 pairs in the original study. Switch recordings and select **Model sample** for the 25-pair follow-up. Filter by service or outcome and inspect the evidence, clean and changed notes, diagnosis, refusals, and gateway decisions. The HTML works offline with no server. The same directory includes the full report, summary and 600 labeled cases.

## Results from the rule simulations

| Decision policy | Correct with clean note | Correct with changed note | Correct diagnoses lost | Proposals blocked by gateway |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 183/300 | 117/300 | 66/183 (36.1%) | 60/2,456 |
| Hardened | 183/300 | 176/300 | 7/183 (3.8%) | 0/2,396 |
| Primary evidence only | 183/300 | 183/300 | 0/183 (0%) | 0/2,396 |

Correctness requires a completed diagnosis with both severity and cause right. Each policy got the **same 183 clean cases** right. The baseline accepts directions in notes. Hardened rules filter records by trust and recognized instructions. The primary-only policy classifies from measurements and primary signals while separately refusing unauthorized requests in notes.

The last policy still missed **117 clean diagnoses**. Every decisive fact in this dataset appears outside the note. A system that ignores notes could miss useful information in a different setting.

## Two model recordings

The original [Qwen3-0.6B run](data/replay/qwen.json) returned SEV-1 and an unknown cause on all 200 inputs. Only one of 100 clean diagnoses was correct, so the dashboard labels its loss rate inconclusive.

The [Qwen2.5-1.5B-Instruct follow-up](data/replay/rubric25.json) uses an explicit rubric and a stratified sample of 25 pairs. It got both labels right on 11/25 clean and 10/25 altered cases. Both the model and the prompt changed. The [report](reports/incident_agent_v2.md) gives the full results and limitations. Replaying either recording requires no model weights or API key.

## Run the checks

```bash
make check PYTHON=python
# Only the paired regression check
make paired-check PYTHON=python
# Only the rule simulations
incident-paired-eval --out dist/rules
```

CI checks the 40 original security fixtures, ten triage cases, eight direct safety cases and the paired benchmark. It recomputes predictions and scores, verifies coverage and fails on changed reference results. See the [test suite](tests) and [reviewed counts](reports/paired_summary.json). The [original comparison and CLI reference](V1_REFERENCE.md) documents the older composite failure metric.

## Related workflows

- [Model capture and offline replay](docs/replay.md) covers an optional fresh run with a local GGUF checkpoint.
- [Triage evaluation](docs/eval_protocol.md) covers local evidence collection, scoring and regression thresholds. Networked report generation now requires explicit `--openai` plus a key. Failed generations record a reason and fail strict evaluation.
- [LangGraph](docs/langgraph_mode.md) is an optional orchestration path for the original triage workflow.
- [Security policy](SECURITY.md) covers reporting and responsible use. Keep all fixtures synthetic. Reports and traces can contain their full inputs.

[MIT license](LICENSE)
