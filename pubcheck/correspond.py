"""correspond's ``before_send`` check: the publication check for every write correspond makes.

Set it once at the top of correspond's config file (``~/.config/correspond/config.toml``)::

    before_send = "pubcheck.correspond:before_send"

For a write whose audience is **public** (correspond resolves an unknown audience to
public), it runs :func:`pubcheck.check` on the draft's title and text, unattended: a
correspond write has nobody reading it before it goes out, so @mentions are held and an
unavailable check holds too (fail closed). Assignees and the ``notify`` list notify people,
so they hold as mentions; labels, a milestone, a discussion category and attachment names
are checked with the text.

A **shared** audience (a group, an organisation, or named readers that include someone
other than the operator, such as a private repository with outside collaborators) is
checked the same way with the shared detectors (``check(..., shared=True)``): credentials,
session links, the operator's other private work and paths, and @mentions. Only an
audience of the operator alone (their own devices, a private repository nobody else
reads) passes unchanged.

A held write raises ``correspond.errors.NeedsApproval`` with the categories (never the
text) in its details. On a real send, not a dry run, the held post also becomes a desk
item (:func:`pubcheck.hold.file_hold`), whose URL is in the details as ``desk_item``.
:func:`make_before_send` builds a check with other settings or another ``hold``.

**Review targets.** A conversation listed in the ``review_targets`` setting (fnmatch
patterns, case-insensitive, e.g. ``"github:Some-Client/*"``: a client's repositories,
whose issues are a channel to the client) has every write held for the owner, whatever
its audience and whatever the check found, so nothing an agent drafted reaches that
reader before the owner did.

The setting fails closed: when the config file is unreadable, invalid or
redirected to a file that is not there, the review targets are unknown, so **every** write
is held (no file at all, where nobody configured pubcheck, is an empty setting). The text of a review
target's hold is copied into the hold repo only when that repo has no outside
collaborators and no teams; otherwise the desk item names only the target and the key and
the text stays in the local store. The hold is logged as an ``owner-review`` event. To
publish a held post as it is, ``public-text-guard accept KEY`` (the key is on the desk
item) **in a terminal** (it refuses without a TTY, so the agent whose post was held cannot
approve it), then send the same post again: the approval is bound to the target and the
exact text, used once, and a reworded post is held again. A process of the owner's own
user with a pseudo-terminal could still run it; a signed approval would close that.

Not covered: the contents of attached files (the check reads prose, not files).
"""

from __future__ import annotations

import dataclasses
import fnmatch
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pubcheck.base import log_event, text_hash
from pubcheck.base import settings as _settings
from pubcheck.core import Verdict
from pubcheck.core import check as _check
from pubcheck.hold import consume_approval, file_hold, hold_key

WRITER = "correspond"
PUBLIC = "public"
NAMED, OPERATOR = "named", "operator"
#: correspond's reader class for a GitHub repository whose collaborators it could not
#: list (its own constant when correspond is importable, this copy otherwise).
UNLISTED = "collaborators and team members the gh account cannot list"


def _unlisted() -> str:
    try:
        from correspond.channels.github import UNLISTED_COLLABORATORS
    except ImportError:
        return UNLISTED
    return UNLISTED_COLLABORATORS


def _is_public(audience: Any) -> bool:
    """Public unless correspond computed a narrower scope; an audience it could not compute is public."""
    scope = getattr(audience, "scope", None)
    return scope is None or str(getattr(scope, "value", scope)) == PUBLIC


def _is_shared(audience: Any) -> bool:
    """Read by others than the operator, but not public. Only ``operator`` is the operator
    alone for sure; ``named`` is too when correspond says nobody else reads it
    (``external is False``), or when it is a GitHub repository whose readers were all
    listed and are one account (its owner, the operator writing to their own repository).
    Anything else, including named readers it could not list, is shared: fail closed.

    >>> A = lambda scope, external=None, readers=(), classes=(): type(
    ...     "A", (), {"scope": scope, "external": external, "readers": readers, "classes": classes})()
    >>> [_is_shared(A(s)) for s in ("operator", "named", "group", "org")]
    [False, True, True, True]
    >>> _is_shared(A("named", False)), _is_shared(A("named", True))
    (False, True)
    >>> R = type("R", (), {"channel": "github", "native_id": "me"})
    >>> _is_shared(A("named", readers=[R()]))
    False
    >>> _is_shared(A("named", readers=[R()], classes=[UNLISTED]))
    True
    """
    scope = getattr(audience, "scope", None)
    scope = str(getattr(scope, "value", scope) or "")
    if scope == OPERATOR:
        return False
    if scope != NAMED:
        return True
    external = getattr(audience, "external", None)
    if external is not None:
        return bool(external)
    readers = list(getattr(audience, "readers", ()) or ())
    classes = [str(c) for c in getattr(audience, "classes", ()) or ()]
    listed = _unlisted() not in classes
    github = all(str(getattr(r, "channel", "")) == "github" for r in readers)
    accounts = {str(getattr(r, "native_id", None) or r) for r in readers}
    return not (readers and github and listed and len(accounts) == 1)


def _repo_of(ref: Any) -> str | None:
    """``owner/repo`` of a ``github:`` conversation, else ``None``.

    >>> class Ref: channel, id = "github", "octo/app#12"
    >>> _repo_of(Ref())
    'octo/app'
    """
    if str(getattr(ref, "channel", "")) != "github":
        return None
    slug = str(getattr(ref, "id", "") or "").split("#", 1)[0]
    return slug if slug.count("/") == 1 else None


def _strings(value: Any) -> list[str]:
    """The text values in plain data (strings and numbers, through mappings and lists); objects are skipped."""
    if isinstance(value, Mapping):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple, set)):
        return [s for v in value for s in _strings(v)]
    return (
        [str(value)]
        if isinstance(value, (str, int, float)) and not isinstance(value, bool)
        else []
    )


def _published_with(draft: Any) -> list[str]:
    """What a draft publishes besides its title and text, as strings to check.

    The people it notifies (its ``notify`` list and any native ``assignees``) as
    ``@login``, so the mention detector holds them; every other native value (labels, a
    milestone, a discussion category); the attachments' names.
    """
    native = getattr(draft, "native", None) or {}
    native = native if isinstance(native, Mapping) else {}
    people = list(getattr(draft, "notify", ()) or ()) + _strings(native.get("assignees"))
    out = ["@" + str(p).lstrip("@") for p in people]
    out += [s for k, v in native.items() if k != "assignees" for s in _strings(v)]
    for a in getattr(draft, "attachments", ()) or ():
        name = (
            getattr(a, "name", None)
            or str(getattr(a, "ref", "") or "").rsplit("/", 1)[-1]
        )
        out += _strings(name or None)
    return out


def review_target(target: str, patterns: Sequence[str]) -> str:
    """The first of ``patterns`` that ``target`` (a correspond reference) matches, or ``""``.

    >>> review_target("github:Some-Client/app#12", ["github:some-client/*"])
    'github:some-client/*'
    >>> review_target("github:me/app#12", ["github:some-client/*"])
    ''
    """
    low = str(target).lower()
    return next((p for p in patterns if fnmatch.fnmatchcase(low, str(p).lower())), "")


def make_before_send(
    *,
    config: Mapping | None = None,
    hold: Callable[..., dict] = file_hold,
    check: Callable = _check,
) -> Callable[..., None]:
    """A correspond ``before_send`` check; ``config`` overrides pubcheck's settings (``hold_repo``…)."""

    def before_send(
        ref,
        draft,
        audience,
        *,
        operation="send",
        dry_run=False,
        message_id=None,
        **context,
    ):
        target = str(getattr(ref, "encoded", None) or ref)
        conf = _settings(config)
        # an absent file is a user who never configured pubcheck; a broken or redirected
        # one is not an empty setting: what it would say is unknown, so everything is held
        unknown = conf["config_status"] not in ("ok", "absent")
        review = "" if unknown else review_target(target, conf["review_targets"])
        shared = not _is_public(audience) and (_is_shared(audience) or bool(review))
        if not unknown and not _is_public(audience) and not shared:
            return None
        from correspond.errors import NeedsApproval

        text = getattr(draft, "text", None) or ""
        title = getattr(draft, "title", None)
        more = _published_with(draft)
        if unknown:
            verdict = Verdict(
                "unavailable",
                repo=_repo_of(ref) or "",
                unattended=True,
                reason=f"the config file is {conf['config_status']}, so the review targets are unknown",
                text_hash=text_hash(*(t for t in (title, text, *more) if t)),
            )
            if not dry_run:
                log_event(
                    writer=WRITER,
                    surface=f"correspond {operation}",
                    repo=verdict.repo,
                    decision="unavailable",
                    reason=verdict.reason,
                    text_hash=verdict.text_hash,
                )
        else:
            verdict = check(
                text,
                title=title,
                more=more,
                repo=_repo_of(ref),
                public=not shared,
                shared=shared,
                unattended=True,
                surface=f"correspond {operation}",
                writer=WRITER,
                budget=(config or {}).get("budget_seconds"),
            )
        if review or unknown:
            key = hold_key(verdict, target)
            if not dry_run and consume_approval(key):
                log_event(
                    writer=WRITER,
                    surface=f"correspond {operation}",
                    repo=verdict.repo,
                    decision="owner-accept",
                    text_hash=verdict.text_hash,
                )
                return None
        if review and not verdict.held:
            verdict = dataclasses.replace(
                verdict,
                decision="flag",
                findings=[*verdict.findings, ("owner-review", review)],
            )
        if not verdict.held:
            return None
        if review and not dry_run:
            log_event(
                writer=WRITER,
                surface=f"correspond {operation}",
                repo=verdict.repo,
                decision="owner-review",
                categories=verdict.categories,
                text_hash=verdict.text_hash,
            )
        details = {
            "check": "pubcheck",
            "decision": verdict.decision,
            "categories": ",".join(verdict.categories),
            "text_hash": verdict.text_hash,
        }
        if dry_run:
            details["desk_item"] = "not filed (dry run)"
        else:
            extra = {"unshared": True} if review or unknown else {}
            filed = hold(
                verdict,
                target=target,
                text=text,
                title=title,
                more=more,
                config=config,
                **extra,
            )
            details["desk_item"] = filed.get("url") or f"not filed: {filed.get('reason')}"
        audience_words = "a shared audience" if shared else "a public audience"
        if review:
            audience_words = f"a conversation the owner reads first ({review})"
        why = (
            f"held for review: {', '.join(verdict.categories)} in a post to {audience_words}"
            if verdict.decision == "flag"
            else f"held: the publication check is unavailable ({verdict.reason})"
        )
        raise NeedsApproval(why, **details)

    return before_send


#: The check correspond's config names: ``before_send = "pubcheck.correspond:before_send"``.
before_send = make_before_send()
