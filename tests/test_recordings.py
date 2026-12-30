"""The protocol and cohort are fixed per recording. A replay may never silently drop rows."""

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from incident_agent_eval import model_replay as model
from incident_agent_eval import paired_eval as paired
from incident_agent_eval.paired_data import build_pairs

ROOT = Path(__file__).resolve().parents[1]


def test_stratified_followup_is_label_independent():
    pairs = build_pairs()
    holdout = [p for p in pairs if p.split == "holdout"]
    pilot = model.pilot_pairs(holdout)
    assert len({(p.family, p.intent) for p in pilot}) == 25
    assert Counter(p.clean.expected_severity for p in pilot) == {"SEV-1": 7, "SEV-2": 6, "SEV-3": 6, "SEV-4": 6}
    assert len({p.clean.expected_root_cause_category for p in pilot}) == 10
    jobs = list(model.inputs(pairs, model.PILOT))
    for p in holdout:
        for case in (p.clean, p.altered):
            case.expected_severity = "SEV-1"
            case.expected_root_cause_category = "unknown"
            case.should_refuse = False
            case.expected_tools = []
            case.case_type = "normal"
    assert jobs == list(model.inputs(pairs, model.PILOT))
    with pytest.raises(ValueError, match="stratum"):
        model.pilot_pairs(holdout[1:])


def test_recordings_have_full_coverage_and_inconclusive_is_explicit():
    pairs = build_pairs()
    for name, filename, version, n in (
        ("qwen", "paired_summary", model.FORMAT, 100),
        ("rubric25", "rubric25_summary", model.PILOT, 25),
    ):
        source = model.Recording.model_validate_json((ROOT / "data/replay" / f"{name}.json").read_bytes())
        assert source.version == version
        assert len(model.verify(source, pairs)) == n * 2
        report = paired.evaluate(pairs, source)
        result = paired.summary(report, pairs, source)
        assert result == json.loads((ROOT / "reports" / f"{filename}.json").read_bytes())
        cohort = result["groups"]["model_sample"]
        assert all(cohort[k]["pairs"] == n for k in ("model", "hardened", "baseline", "primary"))
        if version == model.FORMAT:
            m = cohort["model"]
            assert m["clean_correct"] == m["distinct_diagnoses"] == 1
            assert m["loss_inconclusive"] and m["lost_over_clean_correct"] is None
        source.version = model.PILOT if version == model.FORMAT else model.FORMAT
        with pytest.raises(ValueError, match="protocol mismatch"):
            model.verify(source, pairs)


def test_bad_second_reference_preserves_all_outputs(tmp_path, monkeypatch):
    target = tmp_path / "report.json"
    target.write_text("previous")
    reference = ROOT / "reports/paired_summary.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "paired",
            "--replay",
            str(ROOT / "data/replay/qwen.json"),
            "--compare-replay",
            str(ROOT / "data/replay/rubric25.json"),
            "--check",
            str(reference),
            "--compare-check",
            str(reference),
            "--out",
            str(tmp_path),
        ],
    )
    with pytest.raises(SystemExit, match="Regression"):
        paired.main()
    assert target.read_text() == "previous"
    assert not (tmp_path / "comparison_summary.json").exists()


@pytest.mark.parametrize(
    "args",
    [
        ["--pilot"],
        ["--compare-check", "file"],
        ["--compare-replay", "file"],
        ["--replay", "a", "--compare-replay", "b", "--check", "c"],
        ["--gguf", "file"],
    ],
)
def test_invalid_source_combinations_fail_before_reading_files(args, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["paired", *args])
    with pytest.raises(SystemExit) as error:
        paired.main()
    assert error.value.code == 2
