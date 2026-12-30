from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

_STOP = frozenset(
    "the and for from was with this are has have had into would under after before there without did that during while".split()
)


def _terms(text: str) -> Counter[str]:
    return Counter(t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in _STOP)


def search_markdown_runbooks(runbook_dir: Path, query: str, limit: int = 3) -> list[dict[str, str | int]]:
    """Rank local text by bounded term counts, giving the first heading extra weight."""
    terms = _terms(query)
    if not terms or limit <= 0:
        return []
    matches: list[dict[str, str | int]] = []
    for path in sorted(runbook_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        heading = next((line for line in text.splitlines() if line.startswith("# ")), "")
        title, body = _terms(heading), _terms(text)
        score = sum(min(freq, 2) * (min(body[term], 3) + 3 * (term in title)) for term, freq in terms.items())
        if score:
            matches.append({"source": path.name, "score": score, "snippet": text[:700].strip()})
    # Input path order gives deterministic ties across filesystems.
    return sorted(matches, key=lambda item: int(item["score"]), reverse=True)[:limit]
