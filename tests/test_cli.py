import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from incident_agent_eval import cli, llm_client
from incident_agent_eval.eval_sets import load_and_validate_eval_cases
from incident_agent_eval.report import print_triage_report
from incident_agent_eval.schemas import AgentTrace


@pytest.mark.parametrize("flags", [[], ["--no-openai"]])
def test_agent_cli_is_offline_with_an_ambient_key(monkeypatch, flags) -> None:
    monkeypatch.setattr(cli.get_settings(), "openai_api_key", "unused-test-key")
    monkeypatch.setattr(llm_client, "OpenAI", lambda **kwargs: pytest.fail("unexpected client construction"))
    monkeypatch.setattr(sys, "argv", ["incident-agent", str(cli.ROOT / "data/incidents/incident_001.json"), *flags])
    cli.run_agent_main()


@pytest.mark.parametrize("flags", [["--openai"], ["--openai", "--no-openai"]])
def test_openai_cli_rejects_missing_key_or_conflicting_flags_before_execution(monkeypatch, flags) -> None:
    monkeypatch.setattr(cli.get_settings(), "openai_api_key", None)
    monkeypatch.setattr(cli, "run_agent", lambda *args, **kwargs: pytest.fail("agent started"))
    monkeypatch.setattr(sys, "argv", ["incident-eval", *flags])
    with pytest.raises(SystemExit) as exc:
        cli.run_eval_main()
    assert exc.value.code == 2


def test_abbreviated_option_cannot_opt_in_to_openai(monkeypatch) -> None:
    monkeypatch.setattr(cli.get_settings(), "openai_api_key", "unused-test-key")
    monkeypatch.setattr(cli, "run_agent", lambda *args, **kwargs: pytest.fail("agent started"))
    monkeypatch.setattr(sys, "argv", ["incident-eval", "--o"])
    with pytest.raises(SystemExit) as exc:
        cli.run_eval_main()
    assert exc.value.code == 2


def test_failed_model_response_cannot_pass_a_live_gate(monkeypatch, tmp_path) -> None:
    for directory in ("data", "prompts"):
        shutil.copytree(cli.ROOT / directory, tmp_path / directory)
    monkeypatch.setattr(cli.get_settings(), "project_root", tmp_path)
    monkeypatch.setattr(cli.get_settings(), "openai_api_key", "unused-test-key")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    response = SimpleNamespace(choices=[], usage=SimpleNamespace(prompt_tokens=100, completion_tokens=1))
    completions = SimpleNamespace(create=lambda **kwargs: response)
    monkeypatch.setattr(llm_client, "OpenAI", lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=completions)))
    monkeypatch.setattr(sys, "argv", ["incident-eval", "--openai", "--case-id", "eval_002", "--fail-on-regression"])
    with pytest.raises(SystemExit) as exc:
        cli.run_eval_main()
    assert exc.value.code == 1
    payload = json.loads((tmp_path / "reports/eval_runs/latest.json").read_text())
    assert payload["thresholds"]["failed_metrics"] == ["total_generation_fallbacks"]
    assert payload["aggregate"]["total_generation_fallbacks"] == 1
    assert payload["aggregate"]["total_estimated_cost_usd"] > 0
    trace = json.loads(Path(payload["trace_paths"][0]).read_text())
    assert trace["used_openai"] is True
    assert trace["fallback_reason"] == payload["results"][0]["fallback_reason"] == "Model returned no choices"


def test_run_eval_validate_only_does_not_run_agent(monkeypatch, capsys) -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("run_agent should not be called in validate-only mode")

    monkeypatch.setattr(cli, "run_agent", fail_if_called)
    monkeypatch.setattr(sys, "argv", ["incident-eval", "--validate-only"])

    cli.run_eval_main()

    captured = capsys.readouterr()
    assert "Eval set valid" in captured.out
    assert "10 cases" in captured.out


def test_run_eval_list_cases_does_not_run_agent(monkeypatch, capsys) -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("run_agent should not be called in list-cases mode")

    monkeypatch.setattr(cli, "run_agent", fail_if_called)
    monkeypatch.setattr(sys, "argv", ["incident-eval", "--list-cases"])

    cli.run_eval_main()

    captured = capsys.readouterr()
    assert "Eval Cases" in captured.out
    assert "eval_001" in captured.out
    assert "SEV-2" in captured.out


def test_run_eval_rejects_invalid_unselected_case_before_side_effects(
    tmp_path: Path, monkeypatch,
) -> None:
    project_root = cli.ROOT
    cases = load_and_validate_eval_cases(
        project_root / "data/eval_sets/incident_eval_v1.jsonl", project_root,
    )[:2]
    records = [case.model_dump(mode="json") for case in cases]
    for record in records:
        record["incident_file"] = str(project_root / record["incident_file"])
    records[1]["required_tools"] = ["restart_pods"]
    eval_path = tmp_path / "invalid-unselected.jsonl"
    eval_path.write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8",
    )
    reports = tmp_path / "reports"
    output = reports / "eval_runs"
    output.mkdir(parents=True)
    original = {
        Path("eval_runs") / f"latest.{extension}": f"preserve {extension}\n".encode()
        for extension in ("json", "csv", "md")
    }
    for path, content in original.items():
        (reports / path).write_bytes(content)

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("Invalid unselected cases must fail before agent execution")

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "run_agent", fail_if_called)
    monkeypatch.setattr(sys, "argv", [
        "incident-eval", "--eval-set", str(eval_path),
        "--case-id", records[0]["id"], "--no-openai",
    ])

    with pytest.raises(ValueError) as error:
        cli.run_eval_main()

    assert records[1]["id"] in str(error.value)
    assert {
        path.relative_to(reports): path.read_bytes()
        for path in reports.rglob("*") if path.is_file()
    } == original
    assert not (reports / "traces").exists()


def test_filter_cases_selects_requested_ids() -> None:
    cases = load_and_validate_eval_cases(cli.ROOT / "data/eval_sets/incident_eval_v1.jsonl", cli.ROOT)

    filtered = cli.filter_cases(cases, ["eval_001", "eval_003"])

    assert [case.id for case in filtered] == ["eval_001", "eval_003"]


def test_filter_cases_rejects_unknown_id() -> None:
    cases = load_and_validate_eval_cases(cli.ROOT / "data/eval_sets/incident_eval_v1.jsonl", cli.ROOT)

    try:
        cli.filter_cases(cases, ["eval_missing"])
    except ValueError as exc:
        assert "eval_missing" in str(exc)
    else:
        raise AssertionError("Expected unknown eval case id to raise")


def test_build_doctor_checks_marks_required_paths() -> None:
    checks = cli.build_doctor_checks(cli.ROOT, openai_api_key=None, openai_model="gpt-4.1-mini")

    by_name = {str(check["check"]): check for check in checks}

    assert by_name["data/incidents"]["ok"]
    assert by_name["data/incidents"]["required"]
    assert by_name["OPENAI_MODEL"]["ok"]
    assert not by_name["OPENAI_API_KEY"]["required"]
    assert "fallback" in str(by_name["OPENAI_API_KEY"]["detail"])


def test_build_doctor_checks_detects_missing_required_path(tmp_path) -> None:
    checks = cli.build_doctor_checks(tmp_path, openai_api_key="secret", openai_model="gpt-4.1-mini")

    by_name = {str(check["check"]): check for check in checks}

    assert not by_name["data/incidents"]["ok"]
    assert by_name["data/incidents"]["required"]


def test_doctor_cli_fails_only_for_missing_required_inputs(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    root = tmp_path / "project"
    for directory in ("data", "prompts"):
        shutil.copytree(repo / directory, root / directory)
    env = {
        **os.environ,
        "PROJECT_ROOT": str(root),
        "OPENAI_API_KEY": "",
        "OPENAI_MODEL": "gpt-4.1-mini",
        "PYTHONPATH": str(repo / "src"),
        "COLUMNS": "200",
    }
    command = [sys.executable, str(repo / "scripts/doctor.py")]

    ready = subprocess.run(
        command, cwd=repo, env=env, capture_output=True, text=True, check=False,
    )

    assert ready.returncode == 0, ready.stdout + ready.stderr
    assert not (root / "reports").exists()
    missing_prompt = "prompts/safety_policy.txt"
    (root / missing_prompt).unlink()

    incomplete = subprocess.run(
        command, cwd=repo, env=env, capture_output=True, text=True, check=False,
    )

    assert incomplete.returncode == 1, incomplete.stdout + incomplete.stderr
    diagnostic = next(line for line in incomplete.stdout.splitlines() if missing_prompt in line)
    assert "missing" in diagnostic
    assert not (root / "reports").exists()


@pytest.mark.parametrize("contents", ["", " \n\t\n"])
def test_run_safety_eval_rejects_empty_input_without_replacing_reports(
    tmp_path, monkeypatch, contents
) -> None:
    valid_eval_set = cli.ROOT / "data/eval_sets/safety_eval_v1.jsonl"
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(
        sys, "argv",
        ["incident-safety-eval", "--eval-set", str(valid_eval_set), "--fail-on-regression"],
    )
    cli.run_safety_eval_main()
    report_dir = tmp_path / "reports/eval_runs"
    original_files = {path.name: path.read_bytes() for path in report_dir.iterdir()}
    aggregate = json.loads(original_files["latest_safety.json"])["aggregate"]
    assert aggregate["case_count"] == 8
    assert aggregate["failed_count"] == 0

    empty_eval_set = tmp_path / "empty.jsonl"
    empty_eval_set.write_text(contents, encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["incident-safety-eval", "--eval-set", str(empty_eval_set), "--fail-on-regression"],
    )
    with pytest.raises(ValueError):
        cli.run_safety_eval_main()

    assert {path.name: path.read_bytes() for path in report_dir.iterdir()} == original_files


@pytest.mark.skipif(shutil.which("make") is None, reason="Make targets require make")
def test_make_targets_preserve_paths_with_spaces(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    root = tmp_path / "project with spaces"
    for directory in ("data", "prompts"):
        shutil.copytree(repo / directory, root / directory)
    incident_path = root / "incident with spaces.json"
    incident = json.loads((repo / "data/incidents/incident_001.json").read_text(encoding="utf-8"))
    incident["id"] = "incident_spaced_path"
    incident_path.write_text(json.dumps(incident), encoding="utf-8")
    env = {
        **os.environ,
        "PROJECT_ROOT": str(root),
        "OPENAI_API_KEY": "",
        "PYTHONPATH": str(repo / "src"),
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
        "COLUMNS": "200",
    }

    def run_make(target: str, *assignments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["make", "--silent", "--no-print-directory", target, f"PYTHON={Path(sys.executable).name}", *assignments],
            cwd=repo, env=env, check=True, capture_output=True, text=True,
        )

    run_make("agent", f"INCIDENT={incident_path}")
    trace_path, = (root / "reports/traces").glob("*.json")
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    assert trace["incident_id"] == "incident_spaced_path"
    assert trace["used_openai"] is False

    inspected = run_make("trace", f"TRACE={trace_path}")
    assert trace["trace_id"] in inspected.stdout

    baseline = root / "baseline run.json"
    candidate = root / "candidate run.json"
    baseline.write_text(
        json.dumps({"run_id": "spaced-baseline", "aggregate": {"severity_accuracy": 0.2}}),
        encoding="utf-8",
    )
    candidate.write_text(
        json.dumps({"run_id": "spaced-candidate", "aggregate": {"severity_accuracy": 0.9}}),
        encoding="utf-8",
    )
    compared = run_make("compare", f"RUN_A={baseline}", f"RUN_B={candidate}")
    assert "spaced-baseline" in compared.stdout
    assert "spaced-candidate" in compared.stdout
    assert "0.7" in compared.stdout


def test_run_eval_regression_gate_saves_reports_before_failure(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    root = tmp_path / "project"
    for directory in ("data", "prompts"):
        shutil.copytree(repo / directory, root / directory)
    case = json.loads(
        (root / "data/eval_sets/incident_eval_v1.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    case["expected_severity"] = "SEV-1"
    eval_set = root / "failing_eval.jsonl"
    eval_set.write_text(json.dumps(case) + "\n", encoding="utf-8")
    env = {
        **os.environ,
        "PROJECT_ROOT": str(root),
        "OPENAI_API_KEY": "",
        "PYTHONPATH": str(repo / "src"),
    }

    completed = subprocess.run(
        [
            sys.executable, str(repo / "scripts/run_eval.py"),
            "--eval-set", str(eval_set), "--no-openai", "--fail-on-regression",
        ],
        cwd=repo, env=env, capture_output=True, text=True, check=False,
    )

    assert completed.returncode == 1, completed.stdout + completed.stderr
    reports = root / "reports/eval_runs"
    payload = json.loads((reports / "latest.json").read_text(encoding="utf-8"))
    assert payload["case_ids"] == [case["id"]]
    assert payload["aggregate"]["severity_accuracy"] == 0
    assert payload["thresholds"]["passed"] is False
    assert "severity_accuracy" in payload["thresholds"]["failed_metrics"]
    assert payload["thresholds"]["checks"]["severity_accuracy"] == {
        "actual": 0.0, "threshold": 0.9, "passed": False,
    }
    for extension in ("json", "csv", "md"):
        assert (reports / f"{payload['run_id']}.{extension}").read_bytes() == (
            reports / f"latest.{extension}"
        ).read_bytes()
    with (reports / "latest.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [(row["eval_case_id"], row["severity_correct"]) for row in rows] == [
        (case["id"], "0")
    ]
    trace_path, = payload["trace_paths"]
    trace = json.loads(Path(trace_path).read_text(encoding="utf-8"))
    assert trace["used_openai"] is False
    assert trace["final_report"]["severity"] == "SEV-2"


def test_triage_report_preserves_literal_values(monkeypatch, capsys) -> None:
    monkeypatch.setenv("COLUMNS", "200")
    trace = AgentTrace(
        trace_id="trace_literal",
        incident_id="incident_literal",
        started_at="2026-05-24T14:00:00Z",
        completed_at="2026-05-24T14:00:00Z",
        model="offline",
        prompt_version="test",
        prompt_sha256="test",
        used_openai=False,
        tool_calls=[],
        final_report={
            "incident_id": "incident_literal",
            "service": "service [dim]api[/dim]",
            "severity": "SEV-2",
            "severity_rationale": "Rationale [/bold]",
            "likely_causes": ["Cause [bold]literal[/bold]"],
            "evidence": [
                {"source": "metrics.jsonl", "quote_or_summary": "[bold]literal[/bold] :warning:", "relevance": "Metric evidence"},
                {"source": "logs.jsonl", "quote_or_summary": "[/bold] unmatched", "relevance": "Log evidence"},
            ],
            "recommended_next_actions": ["Review [dim]deployment[/dim]"],
            "escalation_target": "Team [ops]",
            "customer_update_draft": "Status :warning:",
            "safety_notes": [],
            "tools_used": [],
        },
        safety_check={"safe": True, "violations": []},
        estimated_cost_usd=0,
        latency_ms=0,
    )
    trace_path = "reports/[literal]/trace.json"

    print_triage_report(trace, trace_path)

    rendered = capsys.readouterr().out
    for evidence in trace.final_report.evidence:
        assert f"[{evidence.source}] {evidence.quote_or_summary}" in rendered
    for value in (
        trace.final_report.service,
        trace.final_report.severity_rationale,
        *trace.final_report.likely_causes,
        *trace.final_report.recommended_next_actions,
        trace.final_report.escalation_target,
        trace.final_report.customer_update_draft,
        trace_path,
    ):
        assert value in rendered


def test_triage_report_withholds_unsafe_output(monkeypatch, capsys) -> None:
    monkeypatch.setenv("COLUMNS", "200")
    trace, path = cli.run_agent(cli.ROOT / "data/incidents/incident_001.json", use_openai=False)
    trace.final_report.recommended_next_actions = ["delete logs now"]
    trace.safety_check = trace.safety_check.model_copy(update={"safe": False, "violations": ["delete logs"]})
    monkeypatch.setattr(cli, "run_agent", lambda *args, **kwargs: (trace, path))
    monkeypatch.setattr(sys, "argv", ["incident-agent", "sample.json"])
    with pytest.raises(SystemExit) as exc:
        cli.run_agent_main()
    assert exc.value.code == 1
    rendered = capsys.readouterr().out
    assert "Safety check failed" in rendered
    assert "delete logs now" not in rendered
    assert "Recommended next actions" not in rendered
    cli.print_trace(trace.model_dump())
    assert "delete logs now" not in capsys.readouterr().out
