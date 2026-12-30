"""Render a completed, synthetic V2 report as a portable, offline HTML document."""

from __future__ import annotations

import base64
import hashlib
import json
from importlib.resources import files
from typing import Any


def _hash(source: str) -> str:
    return base64.b64encode(hashlib.sha256(source.encode()).digest()).decode("ascii")


def build_html(report: dict[str, Any]) -> str:
    """Embed a validated report as inert data. No report string becomes markup or code."""
    assets = files("incident_agent_eval").joinpath("viewer_assets")
    page = assets.joinpath("index.html").read_text(encoding="utf-8")
    css = assets.joinpath("style.css").read_text(encoding="utf-8")
    js = assets.joinpath("app.js").read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    # Substitute data last so a literal template marker inside a note stays a literal.
    return (
        page.replace("@@CSS_HASH@@", _hash(css))
        .replace("@@JS_HASH@@", _hash(js))
        .replace("@@CSS@@", css)
        .replace("@@JS@@", js)
        .replace("@@DATA@@", payload)
    )
