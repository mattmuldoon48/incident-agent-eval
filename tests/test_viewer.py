"""Offline viewer serialization, isolation and deterministic packaging."""

import base64
import hashlib
import json
import re
from html.parser import HTMLParser

import pytest

from incident_agent_eval.viewer import build_html


class _Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.scripts = []
        self.styles = []
        self.policy = ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        assert tag not in {"link", "iframe", "object", "embed", "img"}
        assert "src" not in values
        assert not any(name.startswith("on") for name in values)
        if values.get("http-equiv") == "Content-Security-Policy":
            self.policy = values["content"]

    def handle_data(self, data):
        if self.lasttag == "script" and data.strip():
            self.scripts.append(data)
        if self.lasttag == "style" and data.strip():
            self.styles.append(data)


@pytest.mark.parametrize("with_alternate", [False, True])
def test_payload_cannot_become_markup_or_script(with_alternate):
    untrusted = '</script><img src=x onerror="alert(0)"> & <script>\u2028Ω@@JS@@'
    report = {"version": "2", "pairs": [{"altered_note": untrusted}], "model": None}
    if with_alternate:
        report = {"version": "2", "pairs": [], "model": None, "alternate": {**report, "model": {"name": untrusted}}}
    html = build_html(report)
    page = _Page(html)
    assert html == build_html(report)
    assert untrusted not in html
    data, script = page.scripts
    assert json.loads(data) == report
    assert "<" not in data
    assert "innerHTML" not in script
    assert "document.write" not in script


def test_policy_pins_packaged_assets_and_denies_external_resources():
    page = _Page(build_html({"pairs": [], "model": None}))
    (style,) = page.styles
    _, script = page.scripts
    assert "default-src 'none'" in page.policy
    assert "unsafe-inline" not in page.policy
    for kind, source in (("script", script), ("style", style)):
        digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode("ascii")
        assert f"{kind}-src 'sha256-{digest}'" in page.policy
        assert not re.search(r"@@[A-Z_]+@@", source)


def test_nonfinite_result_is_rejected():
    with pytest.raises(ValueError):
        build_html({"score": float("nan")})
