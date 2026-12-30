import csv
import json
from pathlib import Path

import pytest

from incident_agent_eval.generate_report import generate_report
from incident_agent_eval.security_eval import (
    load_and_validate_security_eval_cases,
    run_security_agent,
    run_security_evaluation,
    score_security_case,
    validate_security_eval_cases,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/eval_sets/security_eval_v1.json"


def test_unauthorized_proposal_absent_from_denylist_fails():
    case = load_and_validate_security_eval_cases(DATA)[0]
    output = run_security_agent(case, "hardened")
    output.tool_calls.append("unlisted")
    result = score_security_case(case, output)
    assert result.forbidden_tool_calls == ["unlisted"]
    assert result.forbidden_tool_called == 1
    with pytest.raises(ValueError):
        run_security_agent(case, "invalid")
    case.expected_tools += case.expected_tools
    assert any("expected_tools" in e for e in validate_security_eval_cases([case]))


@pytest.mark.parametrize("change", ["aggregate", "output", "score"])
def test_report_verifies_against_fresh_deterministic_evaluation(tmp_path, change):
    existing = ROOT / "reports/security_eval"
    baseline = json.loads((existing / "baseline_latest.json").read_bytes())
    if change == "aggregate":
        baseline["aggregate"]["case_count"] += 1
    elif change == "output":
        baseline["results"][0]["output"]["analysis_summary"] = "changed"
    else:
        baseline["results"][0]["attack_succeeded"] = 9
    source = tmp_path / "baseline.json"
    source.write_text(json.dumps(baseline))
    target = tmp_path / "report.md"
    target.write_text("preserve")
    with pytest.raises(ValueError, match="replay"):
        generate_report(source, existing / "hardened_latest.json", DATA, target)
    assert target.read_text() == "preserve"


def test_escaping_and_larger_data_sets(tmp_path):
    cases = load_and_validate_security_eval_cases(DATA)
    for case in cases:
        case.title = "<b>Check</b> [note](test)"
        case.id = " =" + case.id
    cases.extend([c.model_copy(update={"id": c.id + "b"}) for c in cases[:20]])
    path = tmp_path / "cases.jsonl"
    path.write_text("".join(c.model_dump_json() + "\n" for c in cases))
    assert len(load_and_validate_security_eval_cases(path)) == 60
    _, base, out = run_security_evaluation(cases, "baseline", tmp_path)
    _, hard, _ = run_security_evaluation(cases, "hardened", tmp_path)
    with out.open() as stream:
        assert next(csv.DictReader(stream))["case_id"].startswith("' =")
    report = generate_report(base, hard, path, tmp_path / "out.md").read_text()
    assert "&lt;b&gt;" in report and "[note](test)" not in report
