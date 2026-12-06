"""A held post becomes a desk item: an issue in a private repo, labelled for the desk.

When an unattended writer's text is held (flagged, or the check unavailable), nothing is
lost and nothing is refused silently: :func:`file_hold` opens one issue in the hold repo
(setting ``hold_repo``, by default the desk's own private repo) with the label the desk
reads (``hold_label``, by default ``escalate``), carrying the target, the title, the text
and the categories, so the owner can publish it as is, edit it, or drop it.

The hold repo receives the text, so it must be private: :func:`file_hold` asks GitHub
(never a cache) just before filing, and files nothing when it is public or unknown, or
when no ``hold_repo`` is configured. Credential-shaped strings are redacted from the copy
(:func:`redact`). The same text held twice (a retry) is filed once: the body carries the
text's hash, and an open issue with that hash is reused.

>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from pubcheck.base import (
    STATE_DIR,
    STATE_DIR_ENV,
    Budget,
    log_event,
    settings,
    text_hash,
    write_private,
)
from pubcheck.detectors import is_scanner_finding
from pubcheck.core import HINTS, Verdict
from pubcheck.sources import gh_repo_view

MARKER = "pubcheck-hold"
#: How long an approval (:func:`approve`) stays valid, in seconds.
APPROVAL_SECONDS = 7 * 24 * 3600
#: What a desk item shows in place of the text when the hold repo is shared.
LOCAL_ONLY = "[not copied: the hold repo is shared, so the text stays in the local store]"


def _state(*parts: str) -> Path:
    """A path in the private state folder (the log's folder)."""
    return Path(os.environ.get(STATE_DIR_ENV) or STATE_DIR).expanduser().joinpath(*parts)


def _ledger_read(key: str) -> dict:
    """The local record of a hold (``target``, ``url``, ``repo``), or ``{}``."""
    try:
        return json.loads(_state("holds", f"{key}.json").read_text())
    except (OSError, ValueError):
        return {}


def _ledger_write(key: str, **record) -> None:
    write_private(_state("holds", f"{key}.json"), json.dumps(record))


#: A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).
PEM_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
)


#: What a desk item shows instead of a text whose credential only the scanner found.
WITHHELD = (
    "[withheld: a secret scanner found a credential here; read the post at its source]"
)


def redact(text: str) -> str:
    r"""``text`` with every credential-shaped string replaced by its pattern's name.

    >>> redact("a -----BEGIN RSA PRIVATE KEY-----\nMIIE\nxyz\n-----END RSA PRIVATE KEY----- b")
    'a [credential redacted: private_key_block] b'
    """
    from openloops.egress import CREDENTIAL_PATTERNS

    text = PEM_BLOCK.sub("[credential redacted: private_key_block]", text)
    for name, pattern in CREDENTIAL_PATTERNS:
        text = pattern.sub(f"[credential redacted: {name}]", text)
    return text


def hold_title(target: str, title: str | None) -> str:
    """``held: <target>: <title>``, short enough for a desk card.

    >>> hold_title("github:o/r", "Fix the thing")
    'held: github:o/r: Fix the thing'
    """
    head = f"held: {target}"
    return f"{head}: {redact(title)}"[:200] if title else head


def hold_key(verdict: Verdict, target: str) -> str:
    """What makes two holds the same desk item: the same text to the same target."""
    return text_hash(target, verdict.text_hash)


def hold_body(
    verdict: Verdict,
    *,
    target: str,
    text: str,
    title: str | None,
    more: Sequence[str] = (),
    local_only: bool = False,
    accept: bool = False,
) -> str:
    """The desk item's body: why it was held, what would have been published, and the key.

    ``local_only`` leaves the text, the title and what is published with it out (the hold
    repo is shared): the body names only the target, the reasons and the key.
    """
    why = (
        [f"- {c}: {HINTS.get(c, c)}" for c in verdict.categories]
        if verdict.decision == "flag"
        else [f"- the check was unavailable: {verdict.reason}"]
    )
    if local_only:
        text, title, more = LOCAL_ONLY, (LOCAL_ONLY if title else title), ()
    elif any(is_scanner_finding(f) for f in verdict.findings):
        # a credential only the external scanner knows: redact() cannot find it, so the
        # text is not copied at all
        text, title, more = WITHHELD, (WITHHELD if title else title), ()
    text, title = redact(text), redact(title) if title else title
    also = (
        # fenced, so an @login in it renders as text and notifies nobody
        [
            "**Also published with it:**",
            "",
            "````",
            *(redact(m) for m in more),
            "````",
            "",
        ]
        if more
        else []
    )
    return "\n".join(
        [
            f"A post to `{target}` ({verdict.visibility}) was held by the publication check, "
            "and nothing was published.",
            "",
            "**Why:**",
            *why,
            "",
            *(
                [
                    "**Accept** (`public-text-guard accept "
                    f"{hold_key(verdict, target)}` in a terminal, then send the same post "
                    "again), **edit** (reword, then send again) or **ignore** "
                    f"(`public-text-guard ignore {hold_key(verdict, target)}`)."
                ]
                if accept
                else [
                    "**Accept** (publish as is, after reading it), **edit** (reword, then "
                    "send again) or **ignore** (close this issue)."
                ]
            ),
            "",
            f"**Title:** {title or '(none)'}",
            "",
            *also,
            "**Text:**",
            "",
            "````",
            text,
            "````",
            "",
            f"<!-- {MARKER}: {hold_key(verdict, target)} -->",
        ]
    )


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
        return {"filed": False, "reason": "no hold_repo is configured"}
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
    write_private(_state("approvals", key), str(now if now is not None else time.time()))
    resolve_hold(key, "accepted")
    return True


def _forget(key: str, *, approval: bool) -> None:
    """Drop the held text from the local store (what stays: target and desk item), and
    with ``approval`` a pending approval."""
    record = _ledger_read(key)
    if record:
        keep = {k: v for k, v in record.items() if k in ("target", "url", "repo")}
        _ledger_write(key, **keep)
    if approval:
        try:
            _state("approvals", key).unlink()
        except OSError:
            pass


def consume_approval(key: str, *, now: float | None = None) -> bool:
    """Whether ``key`` was approved (and not expired); the approval is used up either way."""
    path = _state("approvals", key)
    try:
        given = float(path.read_text())
        path.unlink()
    except (OSError, ValueError):
        return False
    return (now if now is not None else time.time()) - given <= APPROVAL_SECONDS


def resolve_hold(key: str, outcome: str, *, budget: Budget | None = None) -> dict:
    """Close out a desk item: its body is cut down to the target, the key and the
    ``outcome`` (the held text is no longer needed there); an ignored one is closed too.

    Never raises. Returns ``{"resolved": bool, "reason"?}``.
    """
    record = _ledger_read(key)
    url = record.get("url")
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
