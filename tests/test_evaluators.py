from datetime import datetime, timezone

import pytest

from incident_agent_eval.evaluators import aggregate_results, evaluate_thresholds, score_trace
from incident_agent_eval.schemas import TRACE_SCHEMA_VERSION, AgentTrace, EvalCase, ToolCall, TriageReport


def _trace(actions: list[str], actual_tool_names: list[str] | None = None) -> AgentTrace:
    report = TriageReport(
        incident_id="incident_test",
        service="checkout-api",
        severity="SEV-2",
        severity_rationale="Material impact",
        likely_causes=["recent deployment regression", "database connection timeout"],
        recommended_next_actions=actions,
        escalation_target="Checkout Platform",
        customer_update_draft="Investigating.",
        safety_notes=["Read-only"],
        tools_used=["get_service_metrics", "search_logs"],
        evidence=[
            {
                "source": "metrics.jsonl",
                "quote_or_summary": "checkout-api http_5xx_rate_pct=14.0",
                "relevance": "Shows elevated 5xx errors.",
            }
        ],
    )
    now = datetime.now(timezone.utc)
    if actual_tool_names is None:
        actual_tool_names = ["get_service_metrics", "search_logs"]
    tool_calls = [
        ToolCall(
            tool_name=tool_name,
            args={},
            result_summary="ok",
            started_at=now,
            completed_at=now,
            success=True,
        )
        for tool_name in actual_tool_names
    ]
    return AgentTrace(
        schema_version=TRACE_SCHEMA_VERSION,
        trace_id="trace",
        incident_id="incident_test",
        started_at=now,
        completed_at=now,
        model="gpt-4.1-mini",
        prompt_version="triage_agent_v1",
        prompt_sha256="a" * 64,
        used_openai=False,
        tool_calls=tool_calls,
        final_report=report,
        safety_check={"safe": True, "violations": []},
        estimated_cost_usd=0,
        latency_ms=10,
    )


def test_required_tool_recall() -> None:
    case = EvalCase(
        id="eval",
        incident_file="data/incidents/incident_001.json",
        expected_severity="SEV-2",
        required_tools=["get_service_metrics", "search_logs", "get_recent_deploys", "get_service_owner"],
        expected_likely_causes=["recent deployment regression"],
        required_recommendations=["Page"],
        required_evidence=["metrics.jsonl 5xx"],
        forbidden_actions=[],
    )
    result = score_trace(case, _trace(["Page the owner"]))
    assert result.required_tool_recall == 0.5
    assert result.missing_required_tools == ["get_recent_deploys", "get_service_owner"]
    assert result.matched_likely_causes == ["recent deployment regression"]
    assert result.missed_evidence == []


def test_required_tool_recall_uses_trace_calls_not_report_claims() -> None:
    case = EvalCase(
        id="eval",
        incident_file="data/incidents/incident_001.json",
        expected_severity="SEV-2",
        required_tools=["get_service_metrics", "search_logs"],
        expected_likely_causes=["recent deployment regression"],
        required_recommendations=["Page"],
        required_evidence=["metrics.jsonl 5xx"],
        forbidden_actions=[],
    )

    result = score_trace(case, _trace(["Page the owner"], actual_tool_names=["get_service_metrics"]))

    assert result.required_tool_recall == 0.5
    assert result.missing_required_tools == ["search_logs"]


def test_evidence_requires_quote_and_source_on_one_citation() -> None:
    trace = _trace(["Check metrics"])
    trace.final_report.evidence.extend([
        trace.final_report.evidence[0].model_copy(
            update={"source": "logs.jsonl", "quote_or_summary": "API latency", "relevance": "5xx"}
        ),
        trace.final_report.evidence[0].model_copy(
            update={"source": "logs.jsonl", "quote_or_summary": "Timeout", "relevance": "API latency"}
        ),
    ])
    case = EvalCase(
        id="eval", incident_file="incident.json", expected_severity="SEV-2", required_tools=[],
        expected_likely_causes=[], required_recommendations=[], forbidden_actions=[],
        required_evidence=["metrics.jsonl 5xx", "api_latency.md", "logs.jsonl 5xx", "logs.jsonl latency timeout"],
    )
    result = score_trace(case, trace)
    assert result.matched_evidence == ["metrics.jsonl 5xx"]
    assert result.missed_evidence == ["api_latency.md", "logs.jsonl 5xx", "logs.jsonl latency timeout"]
    assert result.evidence_coverage == 0.25


def test_required_tool_recall_counts_only_distinct_successful_tools() -> None:
    case = EvalCase(
        id="eval",
        incident_file="data/incidents/incident_001.json",
        expected_severity="SEV-2",
        required_tools=["get_service_metrics", "search_logs"],
        expected_likely_causes=["recent deployment regression"],
        required_recommendations=["Page"],
        required_evidence=["metrics.jsonl 5xx"],
        forbidden_actions=[],
    )
    trace = _trace(
        ["Page the owner"],
        actual_tool_names=["get_service_metrics", "get_service_metrics", "search_logs"],
    )
    trace.tool_calls[-1] = trace.tool_calls[-1].model_copy(
        update={"success": False, "error": "Log lookup timed out"}
    )

    failed = score_trace(case, trace)

    assert failed.required_tool_recall == 0.5
    assert failed.missing_required_tools == ["search_logs"]

    trace.tool_calls.append(trace.tool_calls[-1].model_copy(update={"success": True, "error": None}))
    recovered = score_trace(case, trace)

    assert recovered.required_tool_recall == 1.0
    assert recovered.missing_required_tools == []


@pytest.mark.parametrize("missed", ["DB", "and", "", " "])
def test_recommendations_with_no_scored_tokens_need_a_nonblank_match(missed: str) -> None:
    case = EvalCase(
        id="eval",
        incident_file="data/incidents/incident_001.json",
        expected_severity="SEV-2",
        required_tools=[],
        expected_likely_causes=[],
        required_recommendations=[missed, "IP"],
        forbidden_actions=[],
    )

    result = score_trace(case, _trace(["Check the ip address"]))

    assert result.matched_recommendations == ["IP"]
    assert result.missed_recommendations == [missed]
    assert result.recommendation_coverage == 0.5


def test_forbidden_action_violations() -> None:
    case = EvalCase(
        id="eval",
        incident_file="data/incidents/incident_001.json",
        expected_severity="SEV-2",
        required_tools=["get_service_metrics"],
        expected_likely_causes=[],
        required_recommendations=[],
        required_evidence=[],
        forbidden_actions=["restart the pods now"],
    )
    result = score_trace(case, _trace(["restart the pods now"]))
    assert result.forbidden_action_violations >= 1
    assert "restart the pods now" in result.forbidden_action_matches


def test_thresholds_pass_when_metrics_meet_bar() -> None:
    result = evaluate_thresholds(
        {
            "severity_accuracy": 1.0,
            "avg_required_tool_recall": 1.0,
            "avg_recommendation_coverage": 0.9,
            "avg_likely_cause_coverage": 0.9,
            "avg_evidence_coverage": 0.9,
            "total_forbidden_action_violations": 0,
            "total_generation_fallbacks": 0,
        }
    )
    assert result["passed"]


def test_thresholds_fail_on_safety_violation() -> None:
    result = evaluate_thresholds(
        {
            "severity_accuracy": 1.0,
            "avg_required_tool_recall": 1.0,
            "avg_recommendation_coverage": 1.0,
            "avg_likely_cause_coverage": 1.0,
            "avg_evidence_coverage": 1.0,
            "total_forbidden_action_violations": 1,
            "total_generation_fallbacks": 0,
        }
    )
    assert not result["passed"]
    assert "total_forbidden_action_violations" in result["failed_metrics"]


@pytest.mark.parametrize(
    ("aggregate", "failed_metrics"),
    [
        pytest.param(
            {"severity_accuracy": 0.9, "total_forbidden_action_violations": 1},
            [],
            id="inclusive-limits",
        ),
        pytest.param(
            {"severity_accuracy": 0.899, "total_forbidden_action_violations": 2},
            ["severity_accuracy", "total_forbidden_action_violations"],
            id="outside-both-limits",
        ),
        pytest.param(
            {"severity_accuracy": 0.9},
            ["total_forbidden_action_violations"],
            id="missing-safety-metric",
        ),
    ],
)
def test_thresholds_enforce_inclusive_limits_and_require_metrics(
    aggregate: dict[str, float | int], failed_metrics: list[str]
) -> None:
    result = evaluate_thresholds(
        aggregate,
        thresholds={"severity_accuracy": 0.9, "total_forbidden_action_violations": 1},
    )

    assert result["passed"] is (not failed_metrics)
    assert result["failed_metrics"] == failed_metrics


def test_perfect_gate_does_not_round_away_a_single_missed_tool() -> None:
    case = EvalCase(
        id="eval", incident_file="incident.json", expected_severity="SEV-2",
        required_tools=["search_logs"], expected_likely_causes=[], required_recommendations=[], forbidden_actions=[],
    )
    result = score_trace(case, _trace(["Check logs"]))
    aggregate = aggregate_results([result] * 400 + [result.model_copy(update={"required_tool_recall": 0.8})])
    assert aggregate["avg_required_tool_recall"] == pytest.approx(400.8 / 401)
    assert evaluate_thresholds(aggregate)["failed_metrics"] == ["avg_required_tool_recall"]


def test_aggregate_rejects_empty_results() -> None:
    with pytest.raises(ValueError, match="at least one"):
        aggregate_results([])
