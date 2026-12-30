import sys
import time
from pathlib import Path

import pytest

from incident_agent_eval import cli
from incident_agent_eval.cli import latest_trace_path, resolve_trace_path


def test_latest_trace_path_returns_newest_json(tmp_path: Path) -> None:
    older = tmp_path / "older.json"
    newer = tmp_path / "newer.json"
    older.write_text("{}", encoding="utf-8")
    time.sleep(0.01)
    newer.write_text("{}", encoding="utf-8")

    assert latest_trace_path(tmp_path) == newer


def test_latest_trace_path_ignores_non_json(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("ignore me", encoding="utf-8")
    trace = tmp_path / "trace.json"
    trace.write_text("{}", encoding="utf-8")

    assert latest_trace_path(tmp_path) == trace


def test_resolve_trace_path_uses_explicit_path() -> None:
    assert resolve_trace_path("reports/traces/example.json", latest=False) == Path("reports/traces/example.json")


def test_trace_preserves_literal_tool_and_report_text(capsys) -> None:
    cli.print_trace({
        "trace_id": "trace-1",
        "model": "mock",
        "safety_check": {"safe": True, "violations": []},
        "tool_calls": [{"tool_name": "logs", "success": True, "result_summary": "[info] 4xx"}],
        "final_report": {
            "service": "[staging] billing",
            "severity": "SEV-3",
            "severity_rationale": "Check [error] events",
            "likely_causes": ["Timeout in :rocket:"],
            "recommended_next_actions": ["Check [/health]"],
        },
    })

    output = capsys.readouterr().out
    assert "[info] 4xx" in output
    assert "[staging] billing SEV-3: Check [error] events" in output
    assert "Timeout in :rocket:" in output
    assert "Check [/health]" in output
    assert "[bold]" not in output


@pytest.mark.parametrize(
    "check",
    [
        None,
        {},
        {"safe": "true", "violations": []},
        {"safe": True, "violations": ["restart pods"]},
        {"safe": False, "violations": ["restart pods"]},
        {"safe": True, "violations": []},
    ],
)
def test_inspector_withholds_every_report_field_when_checks_fail(check, capsys) -> None:
    payload = {
        "trace_id": "example",
        "model": "mock",
        "tool_calls": [],
        "final_report": {
            "service": "SENTINEL_SERVICE",
            "severity": "SEV-1",
            "severity_rationale": "SENTINEL_RATIONALE",
            "likely_causes": ["SENTINEL_CAUSE"],
            "recommended_next_actions": ["SENTINEL_ACTION"],
        },
    }
    if check is not None:
        payload["safety_check"] = check
    if check == {"safe": True, "violations": []}:
        payload["final_report"]["severity_rationale"] = "SENTINEL_RATIONALE restart pods"
    cli.print_trace(payload)
    output = capsys.readouterr().out
    assert "Report withheld" in output
    assert "SENTINEL" not in output


@pytest.mark.parametrize("args", [[], ["old.json", "--latest"], ["--latest", "old.json"]])
def test_inspector_requires_exactly_one_trace_source(monkeypatch, args) -> None:
    monkeypatch.setattr(sys, "argv", ["inspect_trace.py", *args])
    monkeypatch.setattr(cli, "resolve_trace_path", lambda *args: pytest.fail("trace selection started"))

    with pytest.raises(SystemExit) as error:
        cli.inspect_trace_main()

    assert error.value.code == 2
