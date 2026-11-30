"""Rewrite planning and applying, with a fake ``gh``: dry run writes nothing, drift blocks edits."""

import hashlib

from pubcheck.rewrite import apply_fix, plan_fixes, rewrite_text

sha = lambda t: hashlib.sha256(t.encode()).hexdigest()


def _pair(kind="pr-comment", text="see /Users/zed/Dropbox/py/proj/t/p/a.py", cats=("abs-path",), ref="N1"):
    u = dict(repo="o/r", kind=kind, number=3, url="u", ref=ref, created="d", text=text)
    h = dict(repo="o/r", kind=kind, number=3, url="u", ref=ref, created="d", categories=list(cats), sha256=sha(text))
    return u, h


def test_rewrite_rules():
    assert rewrite_text("/root/py/proj/x /home/ann/y /root/z") == "$PP/x ~/y ~/z"
    assert rewrite_text("a$HOME/Users/x and src/home/y") == "a$HOME/Users/x and src/home/y"


def test_plan_fixes_only_what_rules_cover():
    (u, h), (u2, h2), (u3, h3) = _pair(), _pair(cats=("abs-path", "credential")), _pair(kind="commit-msg")
    u2["url"] = h2["url"] = "u2"
    u3["url"] = h3["url"] = "u3"
    plans = {p["url"]: p for p in plan_fixes([u, u2, u3], [h, h2, h3])}
    assert plans["u"]["status"] == "fix" and "$PP/t/p/a.py" in plans["u"]["new_text"] and "+see" in plans["u"]["diff"]
    assert plans["u2"]["reason"] == "needs a person: credential"
    assert "cannot be edited" in plans["u3"]["reason"]


def test_apply_edits_only_unchanged_text_and_is_a_noop_for_skips():
    u, h = _pair()
    (fix,) = plan_fixes([u], [h])
    calls = []

    def gh_ok(args):
        calls.append(args)
        return {"data": {"node": {"body": u["text"]}}}

    assert apply_fix(fix, gh=gh_ok) == "edited"
    assert any("updateIssueComment" in a for a in calls[-1])
    calls.clear()
    drifted = lambda args: calls.append(args) or {"data": {"node": {"body": "edited by someone"}}}
    assert apply_fix(fix, gh=drifted) == "skipped: the text changed since the scan"
    assert len(calls) == 1  # read only, no write
    assert apply_fix({"status": "skipped", "reason": "x"}, gh=drifted).startswith("skipped")


def test_issue_body_patches_title_and_body():
    u, h = _pair(kind="issue-body", text="T /home/ann/x\n\nbody /root/a/b")
    (fix,) = plan_fixes([u], [h])
    seen = []

    def gh(args):
        seen.append(args)
        return {"title": "T /home/ann/x", "body": "body /root/a/b"} if "-X" not in args else {}

    assert apply_fix(fix, gh=gh) == "edited"
    assert "title=T ~/x" in seen[-1] and "body=body ~/a/b" in seen[-1]
