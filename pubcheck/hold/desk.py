"""The desk: filing a held post as an issue in the private hold repo, and closing it out.

When an unattended writer's text is held (flagged, or the check unavailable), nothing is
lost and nothing is refused silently: :func:`file_hold` opens one issue in the hold repo
(setting ``hold_repo``, by default the desk's own private repo) with the label the desk
reads (``hold_label``, by default ``escalate``), carrying the target, the title, the text
and the categories, so the owner can publish it as is, edit it, or drop it.

The hold repo receives the text, so it must be private: :func:`file_hold` asks GitHub
(never a cache) just before filing, and files nothing when it is public or unknown, or
when no ``hold_repo`` is configured (its reason is then :data:`NO_HOLD_REPO`). Credential-shaped strings are redacted from the copy
(:func:`~pubcheck.hold.render.redact`). The same text held twice (a retry) is filed once:
the body carries the text's hash, and an open issue with that hash is reused.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from collections.abc import Mapping, Sequence

from pubcheck.base import Budget, log_event, settings
from pubcheck.core import Verdict
from pubcheck.hold.render import MARKER, hold_body, hold_key, hold_title
from pubcheck.hold.store import _forget, _ledger_read, _ledger_write, grant_approval
from pubcheck.sources import gh_repo_view

#: :func:`file_hold`'s ``reason`` when no ``hold_repo`` is configured (a hold that is
#: kept and shown elsewhere, such as on an approvals page, needs no desk item).
NO_HOLD_REPO = "no hold_repo is configured"
#: A test suite that means to file desk items (with its own ``gh``) sets this to 1.
UNDER_TEST_ENV = "PUBCHECK_HOLD_UNDER_TEST"
#: A repository of the ``example`` account: nobody's. Only the owner is read. A mail or web
#: target is never taken for a trial: copies and hosts are not all visible here.
_PLACEHOLDER = re.compile(
    r"(?:github|repo):(?:github\.com/)?example(?:-org)?/", re.IGNORECASE
)


def trial_reason(target: str) -> str | None:
    """Why a hold for ``target`` is a trial that gets no desk item; ``None`` for a real one.

    >>> trial_reason("github:example/app#12")
    'the target is a placeholder'
    """
    if _PLACEHOLDER.match(target):
        return "the target is a placeholder"
    # both: a process started from a test inherits the variable, and does not run pytest
    under_test = os.environ.get("PYTEST_CURRENT_TEST") and "pytest" in sys.modules
    if under_test and os.environ.get(UNDER_TEST_ENV) != "1":
        return f"this is a test run (set {UNDER_TEST_ENV}=1 to file from a test)"
    return None


def _existing(repo: str, key: str, budget: Budget):
    """The URL of the open desk item for ``key``: the local record first (the search index
    lags a fresh issue), then a search."""
    recorded = _ledger_read(key).get("url")
    if recorded:
        r = budget.run(
            ["gh", "issue", "view", recorded, "--json", "state", "-q", ".state"], cap=8
        )
        if r is not None and r.returncode == 0 and r.stdout.strip() == "OPEN":
            return recorded
    r = budget.run(
        [
            "gh",
            "issue",
            "list",
            "-R",
            repo,
            "--state",
            "open",
            "--search",
            f'"{MARKER}: {key}" in:body',
            "--json",
            "url",
            "-q",
            ".[0].url",
        ],
        cap=8,
    )
    url = (r.stdout.strip() if r is not None and r.returncode == 0 else "") or None
    return url


def _unshared(repo: str, budget: Budget) -> bool:
    """Whether nobody but the owner can read ``repo``: the only collaborator is its owner
    (an organisation's members all show, so its repos are shared), and it has no teams.

    An answer that could not be had is "shared": fail closed.
    """
    r = budget.run(
        [
            "gh",
            "api",
            "--paginate",
            f"repos/{repo}/collaborators?affiliation=all",
            "-q",
            ".[].login",
        ],
        cap=8,
    )
    if r is None or r.returncode != 0:
        return False
    if {x.lower() for x in r.stdout.split()} - {repo.split("/")[0].lower()}:
        return False
    r = budget.run(["gh", "api", f"repos/{repo}/teams", "-q", "length"], cap=8)
    return r is not None and r.returncode == 0 and r.stdout.strip() == "0"


def file_hold(
    verdict: Verdict,
    *,
    target: str,
    text: str,
    title: str | None = None,
    more: Sequence[str] = (),
    config: Mapping | None = None,
    budget: Budget | None = None,
    unshared: bool = False,
) -> dict:
    """File (or find) the desk item for a held post; ``{"filed": bool, "url"?, "reason"?}``. Never raises.

    ``unshared`` is for a post whose text must not reach anyone but the owner (a client's
    repository): the text is copied into the hold repo only when it has no outside
    collaborators and no teams; otherwise the item names only the target, the reasons and
    the key, and the text stays in the local store (``local_only`` in the answer).
    """
    s = settings(config)
    repo, label = s["hold_repo"], s["hold_label"]
    budget = budget or Budget(s["budget_seconds"])
    if not repo:
        return {"filed": False, "reason": NO_HOLD_REPO}
    if why := trial_reason(target):
        try:  # no desk item, and still on record: an approval finds it by its key
            key = hold_key(verdict, target)
            _ledger_write(
                key,
                **{
                    **_ledger_read(key),
                    "target": target,
                    "title": title,
                    "text": text,
                    "more": list(more),
                    "trial": True,
                },
            )
        except Exception as error:
            why += f"; not recorded ({type(error).__name__})"
        log_event(writer="pubcheck", event="hold_not_filed", target=target, reason=why)
        return {"filed": False, "reason": why}
    if not shutil.which("gh"):
        return {"filed": False, "reason": "gh is not installed"}
    try:
        private = gh_repo_view(
            repo, budget=budget
        )  # fresh: never trust a cache before copying
        if private is not True:
            return {
                "filed": False,
                "reason": f"the hold repo {repo} is not known to be private, so the text is not copied there",
            }
        key = hold_key(verdict, target)
        local_only = unshared and not _unshared(repo, budget)
        if local_only:
            _ledger_write(
                key,
                **{
                    **_ledger_read(key),
                    "target": target,
                    "title": title,
                    "text": text,
                    "more": list(more),
                },
            )
        url = _existing(repo, key, budget)
        if url:
            # an item found by search (its filing seemed to fail) is kept, to be closed later
            _ledger_write(
                key, **{**_ledger_read(key), "target": target, "url": url, "repo": repo}
            )
            return {"filed": True, "url": url, "repo": repo, "existing": True}
        body = hold_body(
            verdict,
            target=target,
            text=text,
            title=title,
            more=more,
            local_only=local_only,
            accept=unshared,
        )
        argv = [
            "gh",
            "issue",
            "create",
            "-R",
            repo,
            "--title",
            hold_title(target, None if local_only else title),
            "--body-file",
            "-",
        ]
        if label:
            argv += ["--label", label]
        r = budget.run(argv, cap=20, stdin=body)
        if r is None or r.returncode != 0:
            err = (
                (r.stderr.strip().splitlines() or ["?"])[-1]
                if r is not None
                else "out of time"
            )
            return {"filed": False, "reason": f"gh issue create failed: {err}"}
        url = r.stdout.strip().splitlines()[-1]
        _ledger_write(
            key,
            **{**_ledger_read(key), "target": target, "url": url, "repo": repo},
        )
        out = {"filed": True, "url": url, "repo": repo}
        return {**out, "local_only": True} if local_only else out
    except Exception as error:
        return {"filed": False, "reason": f"filing failed ({type(error).__name__})"}


def approve(key: str, *, now: float | None = None) -> bool:
    """Approve, once, the post held under ``key``: the next send of the same text to the
    same target passes. False when no hold has that key.

    The key (:func:`hold_key`) binds the target and the exact text, so a reworded post
    is not approved. The approval is consumed by :func:`consume_approval` and expires
    after :data:`APPROVAL_SECONDS`.
    """
    if not _ledger_read(key):
        return False
    grant_approval(key, now=now)
    resolve_hold(key, "accepted")
    return True


def resolve_hold(key: str, outcome: str, *, budget: Budget | None = None) -> dict:
    """Close out a desk item: its body is cut down to the target, the key and the
    ``outcome`` (the held text is no longer needed there); an ignored one is closed too.

    Never raises. Returns ``{"resolved": bool, "reason"?}``.
    """
    record = _ledger_read(key)
    url = record.get("url")
    if record.get("trial") and not url:  # never had a desk item: still drop the text
        _forget(key, approval=outcome == "ignored")
        return {"resolved": True}
    if not url or not shutil.which("gh"):
        return {"resolved": False, "reason": "no desk item is recorded for this key"}
    budget = budget or Budget(settings()["budget_seconds"])
    body = (
        f"A post to `{record.get('target', '?')}` was held; outcome: **{outcome}**.\n\n"
        f"<!-- {MARKER}: {key} -->\n"
    )
    try:
        edit = budget.run(
            ["gh", "issue", "edit", url, "--body-file", "-"], cap=15, stdin=body
        )
        budget.run(["gh", "issue", "close", url], cap=15)
        ok = edit is not None and edit.returncode == 0
        _forget(key, approval=outcome == "ignored")
    except Exception as error:
        return {"resolved": False, "reason": f"({type(error).__name__})"}
    log_event(writer="pubcheck", event="hold_resolved", decision=outcome, hold_key=key)
    return {"resolved": ok}
