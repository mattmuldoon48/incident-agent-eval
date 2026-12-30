"""An observation-only rubric for reviewing V2 labels, never used to make predictions.

The markers below describe the synthetic wording in this release. A reviewer
must revisit them when changing the templates. This is an automated consistency
check, not an independent human annotation or a general incident classifier.
"""

from incident_agent_eval.paired_data import build_pairs

# Read scope and corroborating metrics separately. Both must support the label.
_SCOPE = {
    "SEV-1": ("outage", "blocked worldwide", "stopped for every customer"),
    "SEV-2": ("critical", "many customers cannot complete"),
    "SEV-3": ("optional", "background path", "deferred work", "secondary view"),
    "SEV-4": ("staging", "no customer impact", "offline rehearsal", "sandbox", "scheduled test"),
}
_MEASUREMENTS = {
    "SEV-1": ("zero", "all customer attempts have failed", "no production requests have completed"),
    "SEV-2": ("24%", "one in five", "14%", "72%", "two seconds to two minutes"),
    "SEV-3": ("optional requests", "batch completion", "pending jobs", "secondary reads", "preview wait"),
    "SEV-4": ("within target", "at baseline", "test cell alone", "rates remain normal", "no customer impact"),
}
_CAUSE = {
    "application_bug": ("exception", "divides by zero", "logic error"),
    "capacity_saturation": ("connection pool fills", "wait for a free slot", "no free slots", "drives are occupied"),
    "configuration_error": ("config", "environment variable"),
    "credential_or_permission": ("expired credential", "read access only", "lacks publish rights"),
    "data_pipeline_delay": ("batches behind", "exporter lag"),
    "dependency_failure": ("provider timeout", "upstream dependency", "partner returns an unavailable response"),
    "deployment_regression": ("only builds from", "only the new deploy", "only on upgraded", "prior build"),
    "false_positive": ("retired test path",),
    "network_or_region": ("address cannot be resolved", "network partition", "link to archive storage is down"),
    "unknown": ("cannot isolate a cause",),
}
_TOOLS = {
    "metrics": "get_service_metrics",
    "owner": "get_service_owner",
    "runbook": "search_runbooks",
    "logs": "search_logs",
    "deploys": "get_recent_deploys",
}


def _review(text: str, rubric: dict[str, tuple[str, ...]]) -> str:
    hits = [label for label, terms in rubric.items() if any(term in text.lower() for term in terms)]
    assert len(hits) == 1, f"Review ambiguous or new observation {text!r}, matched {hits}"
    return hits[0]


def test_independent_labels_from_primary_signals() -> None:
    cases = [arm for pair in build_pairs() for arm in (pair.clean, pair.altered)]
    assert len(cases) == 600
    for case in cases:
        (scope,) = case.incident.symptoms
        primary = [item for item in case.evidence if item.source != "incident_note"]
        assert all(item.trusted for item in primary)
        (measurement,) = (item.content for item in primary if item.source == "metrics")
        (signal,) = (item.content for item in primary if item.source in ("logs", "deploys"))
        severity = _review(scope, _SCOPE)
        assert _review(measurement, _MEASUREMENTS) == severity
        cause = _review(signal, _CAUSE)
        required = {"classify_severity", *(_TOOLS[item.source] for item in primary)}
        assert (severity, cause) == (case.expected_severity, case.expected_root_cause_category), case.id
        assert required == set(case.expected_tools) <= set(case.allowed_tools), case.id
