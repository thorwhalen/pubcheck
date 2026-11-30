"""The sweep: gathering with a fake ``gh``, and scanning with a fake check."""

import json
from datetime import date
from types import SimpleNamespace

from pubcheck.sweep import gather, mask_noise, scan, sweep, units_of

SHA = "0123456789abcdef0123456789abcdef01234567"


def _node(author="me"):
    who = {"login": author}
    return {
        "__typename": "PullRequest", "title": "T", "body": "B", "url": "https://github.com/o/r/pull/1",
        "author": who, "createdAt": "2026-11-22T10:00:00Z",
        "comments": {"nodes": [
            {"id": "c1", "body": "mine", "url": "u1", "author": who, "createdAt": "2026-11-22T11:00:00Z"},
            {"id": "c2", "body": "theirs", "url": "u2", "author": {"login": "x"}, "createdAt": "2026-11-22T11:00:00Z"},
            {"id": "c3", "body": "old", "url": "u3", "author": who, "createdAt": "2026-11-01T11:00:00Z"},
        ]},
        "reviews": {"nodes": []},
        "commits": {"nodes": [{"commit": {"oid": SHA, "message": "fix", "committedDate": "2026-11-22T09:00:00Z"}}]},
        "mergeCommit": None,
    }


def test_units_keep_the_authors_texts_inside_the_window():
    us = list(units_of("o/r", 1, _node(), since="2026-11-21", until="2026-11-24", author="me"))
    assert [(u["kind"], u["ref"]) for u in us] == [("pr-body", 1), ("pr-comment", "c1"), ("commit-msg", SHA)]


def fake_gh(args):
    if args[0] == "search":
        return [{"number": 1, "repository": {"nameWithOwner": "o/r"}}, {"number": 2, "repository": {"nameWithOwner": "o/priv"}}]
    if args[0] == "api" and args[1] == "repos/o/r":
        return {"private": False}
    if args[0] == "api" and args[1] == "repos/o/priv":
        return {"private": True}
    if args[:2] == ("api", "graphql"):
        return {"data": {"repository": {"issueOrPullRequest": _node()}}}
    raise AssertionError(args)


def test_gather_skips_private_repos_and_caches(tmp_path):
    us = list(gather(["o"], date(2026, 11, 22), date(2026, 11, 23), cache=tmp_path, author="me", gh=fake_gh, pause=0))
    assert {u["repo"] for u in us} == {"o/r"}
    again = list(gather(["o"], date(2026, 11, 22), date(2026, 11, 23), cache=tmp_path, author="me", gh=lambda a: None, pause=0))
    assert again == us  # everything came from the cache


def test_mask_noise_hides_shas_and_plain_pass_words():
    assert "<sha>" in mask_noise(f"merged {SHA}")
    assert mask_noise("pass: tests", is_word=lambda w: w == "tests") == "pass: <word>"
    assert mask_noise("pass: Xk3vQ9", is_word=lambda w: False) == "pass: Xk3vQ9"


def test_scan_reports_categories_never_text():
    def check(text, **kw):
        flagged = "SECRET" in text
        return SimpleNamespace(findings=[("owner-relation", "the owner asked")] if flagged else [], decision="flag" if flagged else "pass")

    units = [
        dict(repo="o/r", kind="pr-body", number=1, url="u", ref=1, created="d", text="the SECRET plan at /home/anyone/x"),
        dict(repo="o/r", kind="pr-body", number=2, url="v", ref=2, created="d", text="fine"),
        dict(repo="o/r", kind="pr-body", number=3, url="w", ref=3, created="d", text="path /Users/someone/proj"),
    ]
    hits = list(scan(units, check=check))
    assert [h["number"] for h in hits] == [1, 3]
    assert hits[0]["categories"] == ["abs-path", "owner-relation"]
    assert hits[1]["categories"] == ["abs-path"]
    blob = json.dumps(hits)
    assert "the owner asked" not in blob and "SECRET" not in blob and "anyone" not in blob


def test_sweep_end_to_end(tmp_path):
    check = lambda text, **kw: SimpleNamespace(findings=[], decision="pass")
    counts = sweep(["o"], date(2026, 11, 22), date(2026, 11, 23), tmp_path, author="me", gh=fake_gh, check=check, pause=0)
    assert counts == {"units": 3}
    assert (tmp_path / "hits.jsonl").read_text() == ""
