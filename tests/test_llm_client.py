from pathlib import Path
from types import SimpleNamespace

import pytest
from openai import APIConnectionError, DefaultHttpxClient

from incident_agent_eval import llm_client

ROOT = Path(__file__).resolve().parents[1]


def _context() -> dict:
    return {
        "incident": {
            "id": "incident_001",
            "service": "checkout-api",
            "summary": "Elevated 5xx errors and latency after recent deploy",
            "symptoms": ["5xx rate increased to 14%"],
            "started_at": "2026-05-24T14:05:00Z",
        },
        "metrics": [
            {
                "timestamp": "2026-05-24T14:08:00Z",
                "service": "checkout-api",
                "metric": "http_5xx_rate_pct",
                "value": 14.0,
            }
        ],
        "deploys": [],
        "logs": [],
        "runbooks": [],
        "owner": {"team": "Checkout Platform", "escalation": "checkout@example.com"},
        "severity": {"severity": "SEV-2", "explanation": "Material impact."},
        "tools_used": ["get_service_metrics"],
    }


def _settings(api_key: str | None) -> SimpleNamespace:
    return SimpleNamespace(openai_api_key=api_key, openai_model="gpt-4.1-mini", project_root=ROOT)


def test_generate_triage_report_uses_fallback_without_api_key(monkeypatch) -> None:
    monkeypatch.setattr(llm_client, "get_settings", lambda: _settings(None))

    report, usage, used_openai = llm_client.generate_triage_report(_context())

    assert report.incident_id == "incident_001"
    assert usage.input_tokens == 0
    assert not used_openai


def test_generate_triage_report_validates_prompt_version_without_api_key(monkeypatch) -> None:
    monkeypatch.setattr(llm_client, "get_settings", lambda: _settings(None))

    with pytest.raises(FileNotFoundError, match="Prompt file not found"):
        llm_client.generate_triage_report(_context(), prompt_version="missing_prompt")


def test_prompt_sha256_returns_stable_hash(monkeypatch) -> None:
    monkeypatch.setattr(llm_client, "get_settings", lambda: _settings(None))

    digest = llm_client.prompt_sha256("triage_agent_v1")

    assert len(digest) == 64
    assert digest == llm_client.prompt_sha256("triage_agent_v1")


def test_generate_triage_report_can_force_no_openai(monkeypatch) -> None:
    def fail_if_called(**_kwargs):
        raise AssertionError("OpenAI client should not be constructed")

    monkeypatch.setattr(llm_client, "get_settings", lambda: _settings("test-key"))
    monkeypatch.setattr(llm_client, "OpenAI", fail_if_called)

    report, usage, used_openai = llm_client.generate_triage_report(_context(), use_openai=False)

    assert report.incident_id == "incident_001"
    assert usage.input_tokens == 0
    assert not used_openai


def test_generate_triage_report_falls_back_on_openai_error(monkeypatch) -> None:
    with DefaultHttpxClient() as client:
        request = client.build_request("POST", "https://api.openai.com/v1/chat/completions")

    class FailingCompletions:
        def create(self, **_kwargs):
            raise APIConnectionError(request=request)

    class FailingClient:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(completions=FailingCompletions())

    monkeypatch.setattr(llm_client, "get_settings", lambda: _settings("test-key"))
    monkeypatch.setattr(llm_client, "OpenAI", FailingClient)

    report, usage, used_openai = llm_client.generate_triage_report(_context())

    assert report.incident_id == "incident_001"
    assert usage.input_tokens == 0
    assert not used_openai


def test_generate_triage_report_preserves_usage_on_schema_fallback(monkeypatch) -> None:
    class InvalidCompletions:
        def create(self, **_kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
                usage=SimpleNamespace(prompt_tokens=100, completion_tokens=25),
            )

    class InvalidResponseClient:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(completions=InvalidCompletions())

    monkeypatch.setattr(llm_client, "get_settings", lambda: _settings("test-key"))
    monkeypatch.setattr(llm_client, "OpenAI", InvalidResponseClient)

    report, usage, used_openai = llm_client.generate_triage_report(_context())

    assert report.incident_id == "incident_001"
    assert report.severity == "SEV-2"
    assert (usage.input_tokens, usage.output_tokens) == (100, 25)
    assert used_openai is True
    assert llm_client.estimate_report_cost("gpt-4.1-mini", usage) > 0
