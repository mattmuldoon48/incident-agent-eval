from incident_agent_eval.runbooks import search_markdown_runbooks


def test_rank_title_over_repetition_and_match_whole_tokens(tmp_path):
    (tmp_path / "a.md").write_text("# Secondary\n" + " queue " * 20)
    (tmp_path / "b.md").write_text("# Queue delays\n")
    (tmp_path / "c.md").write_text("# Enqueued\n")
    results = search_markdown_runbooks(tmp_path, "queue, the queue (queue)")
    assert [item["source"] for item in results] == ["b.md", "a.md"]
    assert search_markdown_runbooks(tmp_path, "the for and") == []
    assert search_markdown_runbooks(tmp_path, "queue", limit=0) == []


def test_deterministic_tie_and_empty_file(tmp_path):
    for name in ("z.md", "a.md", "unused.md"):
        (tmp_path / name).write_text("# Bucket limits" if name != "unused.md" else "")
    assert search_markdown_runbooks(tmp_path, "bucket-limits", limit=1)[0]["source"] == "a.md"
