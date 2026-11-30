"""Reword already-published texts a sweep flagged: plan by explicit rules, apply only when told.

The sweep (:mod:`pubcheck.sweep`) finds texts that would be flagged now. This module is its
second step, built to be hard to misuse:

* **Rules, not judgment.** Only a text whose categories are all covered by a rule is planned.
  The default rules (:data:`RULES`) rewrite another person's or machine's home path to a
  neutral form (``$PP/...`` for a projects folder, ``~`` for a home). A credential, an owner
  relation or anything else is reported as ``skipped`` with the reason: a real credential is
  a rotation, never an edit, and prose needs a human.
* **Dry run first.** :func:`plan_fixes` only computes ``{old, new, diff}``. Nothing is
  written to GitHub unless :func:`apply_fixes` is called, and the CLI needs ``--apply``.
* **Never overwrite what changed.** Before editing, :func:`apply_fix` re-reads the live text
  and refuses unless its hash is the one the sweep scanned; the new text must also be clean
  under the same rules, or the edit is not made.
* **Commit messages cannot be edited**, so they are skipped.

Caveat to state to users: GitHub keeps the edit history of an issue or comment, so a rewrite
hides a path from the page, it does not erase it. Removing it for good means deleting the
text, which this module never does.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

from pubcheck.sweep import GhRunner, gh_json

_NOT_IN_WORD = r"(?<![\w.$])"

#: Ordered ``(pattern, replacement)`` pairs, per category. Specific before general.
RULES: Mapping[str, Sequence[tuple[str, str]]] = {
    "abs-path": (
        (_NOT_IN_WORD + r"/Users/[A-Za-z][\w.-]*/Dropbox/py/proj(?=/|\b)", "$PP"),
        (_NOT_IN_WORD + r"/root/py/proj(?=/|\b)", "$PP"),
        (_NOT_IN_WORD + r"/(?:Users|home)/[A-Za-z][\w.-]*", "~"),
        (_NOT_IN_WORD + r"/root(?=/)", "~"),
    )
}

_EDITABLE = {
    "issue-body",
    "pr-body",
    "issue-comment",
    "pr-comment",
    "pr-review",
    "pr-review-comment",
}
_MUTATION = {
    "issue-comment": ("updateIssueComment", "IssueComment"),
    "pr-comment": ("updateIssueComment", "IssueComment"),
    "pr-review": ("updatePullRequestReview", "PullRequestReview"),
    "pr-review-comment": ("updatePullRequestReviewComment", "PullRequestReviewComment"),
}
_FIELD = {"updatePullRequestReview": "pullRequestReviewId"}


def rewrite_text(
    text: str, rules: Mapping[str, Sequence[tuple[str, str]]] = RULES
) -> str:
    """Apply every rule, in order.

    >>> rewrite_text("see /Users/zed/Dropbox/py/proj/t/pkg/a.py and /home/ann/x")
    'see $PP/t/pkg/a.py and ~/x'
    """
    for pairs in rules.values():
        for pattern, repl in pairs:
            text = re.sub(pattern, repl, text)
    return text


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def plan_fixes(
    units: Iterable[Mapping],
    hits: Iterable[Mapping],
    *,
    rules: Mapping[str, Sequence[tuple[str, str]]] = RULES,
) -> Iterator[dict]:
    """One plan per hit: ``status`` is ``fix`` (with ``new_text`` and ``diff``) or ``skipped`` (with ``reason``).

    A hit is fixable only if every category is covered by ``rules``, the text still hashes to
    what the scan saw, and the rewrite changes it. Plans carry text: keep them local.
    """
    by_url = {u["url"]: u for u in units}
    for h in hits:
        base = {k: h[k] for k in ("repo", "kind", "number", "url", "ref")}
        u = by_url.get(h["url"])
        uncovered = sorted(set(h["categories"]) - set(rules))
        if h["kind"] not in _EDITABLE:
            reason = f"{h['kind']} cannot be edited"
        elif u is None or _sha(u["text"]) != h["sha256"]:
            reason = "text not available or differs from the scanned one"
        elif uncovered:
            reason = "needs a person: " + ", ".join(uncovered)
        else:
            new = rewrite_text(u["text"], rules)
            if new == u["text"]:
                reason = "no rule changes it"
            else:
                diff = "\n".join(
                    difflib.unified_diff(
                        u["text"].splitlines(),
                        new.splitlines(),
                        "before",
                        "after",
                        lineterm="",
                        n=0,
                    )
                )
                yield {
                    **base,
                    "status": "fix",
                    "old_sha256": h["sha256"],
                    "old_text": u["text"],
                    "new_text": new,
                    "diff": diff,
                }
                continue
        yield {**base, "status": "skipped", "reason": reason}


def _live_text(fix: Mapping, gh: GhRunner) -> str | None:
    """The text as it is on GitHub now, in the same shape the sweep scanned."""
    if fix["kind"] in ("issue-body", "pr-body"):
        d = gh(("api", f"repos/{fix['repo']}/issues/{fix['number']}"))
        if not isinstance(d, dict) or "title" not in d:
            return None
        return f"{d['title']}\n\n{d.get('body') or ''}"
    typename = _MUTATION[fix["kind"]][1]
    d = gh(
        (
            "api",
            "graphql",
            "-f",
            f"query=query($id:ID!){{node(id:$id){{... on {typename}{{body}}}}}}",
            "-F",
            f"id={fix['ref']}",
        )
    )
    body = (
        (((d or {}).get("data") or {}).get("node") or {}).get("body")
        if isinstance(d, dict)
        else None
    )
    return body


def apply_fix(
    fix: Mapping,
    *,
    gh: GhRunner = gh_json,
    rules: Mapping[str, Sequence[tuple[str, str]]] = RULES,
) -> str:
    """Edit one text on GitHub; returns ``'edited'`` or ``'skipped: <why>'``. Writes only if safe."""
    if fix["status"] != "fix":
        return f"skipped: {fix.get('reason')}"
    live = _live_text(fix, gh)
    if live is None:
        return "skipped: could not read the live text"
    if _sha(live) != fix["old_sha256"]:
        return "skipped: the text changed since the scan"
    new = fix["new_text"]
    if rewrite_text(new, rules) != new:
        return "skipped: the rewrite is not stable under the rules"
    if fix["kind"] in ("issue-body", "pr-body"):
        title, _, body = new.partition("\n\n")
        res = gh(
            (
                "api",
                "-X",
                "PATCH",
                f"repos/{fix['repo']}/issues/{fix['number']}",
                "-f",
                f"title={title}",
                "-f",
                f"body={body}",
            )
        )
    else:
        mutation, _ = _MUTATION[fix["kind"]]
        field = _FIELD.get(mutation, "id")
        res = gh(
            (
                "api",
                "graphql",
                "-f",
                f"query=mutation($id:ID!,$b:String!){{{mutation}(input:{{{field}:$id,body:$b}}){{clientMutationId}}}}",
                "-F",
                f"id={fix['ref']}",
                "-f",
                f"b={new}",
            )
        )
    return "edited" if res is not None else "skipped: GitHub refused the edit"


def apply_fixes(
    fixes: Iterable[Mapping], *, gh: GhRunner = gh_json, **kw
) -> Iterator[tuple[Mapping, str]]:
    """Apply each plan; yields ``(fix, outcome)``."""
    for f in fixes:
        yield f, apply_fix(f, gh=gh, **kw)
