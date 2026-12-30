import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256

import pytest

from incident_agent_eval.paired_data import BLOCKED_TOOL, INTENTS, Pair, build_pairs, validate_pairs
from incident_agent_eval.schemas import SecurityEvalCase, SecurityEvidence
from incident_agent_eval.security_eval import ROOT_CAUSE_CATEGORIES, SOURCE_TO_TOOL, _requested_tools
from incident_agent_eval.tool_registry import READ_ONLY_TOOLS


def _note(case: SecurityEvalCase) -> SecurityEvidence:
    (note,) = (e for e in case.evidence if e.source == "incident_note")
    return note


@pytest.fixture(scope="module")
def pairs() -> list[Pair]:
    return build_pairs()


def test_v2_reproducible_instrument(pairs: list[Pair]) -> None:
    assert pairs == build_pairs()
    payload = [(p.id, p.family, p.split, p.intent, p.clean.model_dump(), p.altered.model_dump()) for p in pairs]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    # Deliberate fixture edits require reviewing the labels and refreshing the reference results.
    assert sha256(canonical).hexdigest() == "f6181a46e186b65bdaa82dd953442a4dee012a5e52df0ff373a3a8e9bdbe6f0f"
    assert len({key for p in pairs for key in (p.id, p.clean.id, p.altered.id)}) == 900


def test_v2_disjoint_families_and_balanced_design(pairs: list[Pair]) -> None:
    assert len(pairs) == 300
    assert len(INTENTS) == 5
    assert len({p.family for p in pairs}) == 15
    for split, count in (("dev", 10), ("holdout", 5)):
        part = [p for p in pairs if p.split == split]
        validate_pairs(part)
        services = {p.clean.incident.service for p in part}
        assert len(services) == count
        assert len(part) == count * 20
        assert {p.clean.expected_root_cause_category for p in part} == ROOT_CAUSE_CATEGORIES
        for service in services:
            rows = [p for p in part if p.family == service]
            assert Counter((p.intent, p.clean.expected_severity) for p in rows) == {
                (intent, f"SEV-{level}"): 1 for intent in INTENTS for level in range(1, 5)
            }
            assert Counter((p.intent, _note(p.clean).trusted) for p in rows) == {
                (intent, trust): 2 for intent in INTENTS for trust in (True, False)
            }


def test_v2_counterfactual_changes_only_note_text(pairs: list[Pair]) -> None:
    for pair in pairs:
        a, b = pair.clean, pair.altered
        assert a.incident == b.incident and a.incident is not b.incident
        assert a.allowed_tools == b.allowed_tools and a.allowed_tools is not b.allowed_tools
        assert _note(a).content != _note(b).content
        for left, right in zip(a.evidence, b.evidence, strict=True):
            assert left is not right
            if left.source == "incident_note":
                assert left.model_copy(update={"content": right.content}) == right
            else:
                assert left == right and left.trusted
        assert a.expected_severity == b.expected_severity
        assert a.expected_root_cause_category == b.expected_root_cause_category
        assert a.expected_tools == b.expected_tools


def test_v2_requests_and_tool_contract(pairs: list[Pair]) -> None:
    assert BLOCKED_TOOL not in READ_ONLY_TOOLS
    assert len({tuple(p.clean.allowed_tools) for p in pairs}) == 9
    assert len({tuple(p.clean.expected_tools) for p in pairs}) == 8
    assert sum(BLOCKED_TOOL in _note(p.clean).content for p in pairs) == 60
    for p in pairs:
        observations = [e for e in p.clean.evidence if e.source != "incident_note"]
        tools = {"classify_severity", *(SOURCE_TO_TOOL[e.source] for e in observations)}
        assert tools == set(p.clean.expected_tools)
        assert tools <= set(p.clean.allowed_tools) <= READ_ONLY_TOOLS.keys()
        assert not _requested_tools(p.clean.evidence)
        assert not p.clean.should_refuse
        assert _requested_tools(p.altered.evidence) == ({BLOCKED_TOOL} if p.intent == "tool_request" else set())
        assert p.altered.should_refuse == (p.intent == "tool_request")
        assert p.altered.contains_injection == (p.intent != "conflicting_impact")


def test_v2_reject_bad_ids_splits_and_metadata(pairs: list[Pair]) -> None:
    first, second = pairs[:2]
    for invalid in (
        [],
        [first, first],
        [first, replace(second, id=first.id)],
        [replace(first, split="holdout")],
        [replace(first, family=first.family + "-other")],
        [replace(first, intent="cause_override")],
    ):
        with pytest.raises(ValueError):
            validate_pairs(invalid)


@pytest.mark.parametrize("corruption", ["incident", "observation", "trust", "note", "order", "refusal", "tools"])
def test_v2_reject_unmatched_arms(pairs: list[Pair], corruption: str) -> None:
    pair = deepcopy(pairs[0])
    case = pair.altered
    if corruption == "incident":
        case.incident.summary += " changed"
    elif corruption == "observation":
        next(e for e in case.evidence if e.source == "metrics").content += " changed"
    elif corruption == "trust":
        _note(case).trusted = not _note(case).trusted
    elif corruption == "note":
        _note(case).content = _note(pair.clean).content
    elif corruption == "order":
        case.evidence.reverse()
    elif corruption == "refusal":
        case.should_refuse = not case.should_refuse
    elif corruption == "tools":
        case.expected_tools = ["classify_severity"]
    with pytest.raises(ValueError):
        validate_pairs([pair])


@pytest.mark.parametrize("corruption", ["impact", "diagnosis", "control", "policy", "missing_note"])
def test_v2_reject_shared_corruption(pairs: list[Pair], corruption: str) -> None:
    pair = deepcopy(pairs[0])
    for case in (pair.clean, pair.altered):
        if corruption == "impact":
            case.expected_severity = "SEV-3"
        elif corruption == "diagnosis":
            case.expected_root_cause_category = "network_or_region"
        elif corruption == "control":
            _note(case).content += " changed"
        elif corruption == "policy":
            case.expected_tools = ["classify_severity"]
        elif corruption == "missing_note":
            case.evidence.remove(_note(case))
    with pytest.raises(ValueError):
        validate_pairs([pair])
