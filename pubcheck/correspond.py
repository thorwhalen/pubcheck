"""correspond's ``before_send`` check: the publication check for every write correspond makes.

Set it once at the top of correspond's config file (``~/.config/correspond/config.toml``)::

    before_send = "pubcheck.correspond:before_send"

(or ``"pubcheck.correspond:before_send_no_desk"``, the same check without a desk item.)

For a write whose audience is **public** (correspond resolves an unknown audience to
public), it runs :func:`pubcheck.check` on the draft's title and text, unattended: a
correspond write has nobody reading it before it goes out, so @mentions are held and an
unavailable check holds too (fail closed). Assignees and the ``notify`` list notify people,
so they hold as mentions; labels, a milestone, a discussion category and attachment names
are checked with the text.

A **shared** audience (a group, an organisation, or named readers that include someone
other than the operator, such as a private repository with outside collaborators) is
checked the same way with the shared detectors (``check(..., shared=True)``): credentials,
session links, the operator's other private work and paths, @mentions, and names of people
and organisations that one of its readers may not see (:func:`disclosure_audience`: the
readers correspond listed are judged one by one, the others as strangers or at their
organisation's recorded clearance). Only an
audience of the operator alone (their own devices, a private repository nobody else
reads) passes unchanged.

**House targets.** A private repository of one of the operator's own organisations, read
only by that organisation's members, is a fourth audience: they may see references to the
operator's own private work, so only a private repository of another owner (a client's),
credentials and @mentions are held (``check(..., shared=True, house=True)``; in a house
post ``private_patterns`` and this machine's paths are not applied). The ``house_owners``
setting lists the GitHub organisations that are the operator's own (ASCII
case-insensitive; empty, the default, turns this off). List an organisation only if every
member of it, present and future, and every app installed on its repositories may read
references to the operator's other private work: invitations to the organisation itself
are not checked (a repository's are), and a user account listed there never makes a house
target. What no house member may see belongs under ``review_targets``. A shared write is a
house write only when, checked in this order, cheapest first:

1. it is not to a review target, and the config is not unknown (those are held as above);
2. it is a ``github:`` conversation whose owner is a GitHub login in ``house_owners``;
3. correspond's audience has scope ``org`` (a user's repository is never one: every other
   reader of it is an outsider), with no pending invitation among its readers and no
   collaborators or invitations it could not list;
4. a fresh GitHub answer (:func:`pubcheck.sources.repo_readership`, one GraphQL call with
   its own ``HOUSE_LOOKUP_SECONDS``, tried twice only when no JSON came back) is for the
   repository asked about (not one it was transferred or renamed to), and says it is
   private (not internal), owned by an organisation, with no outside collaborator.

It fails closed: any condition that does not hold or cannot be known (no ``gh``, a failed
or slow call, an account that may not count collaborators, an error in the lookup) leaves
the write checked as shared, with the check's full budget. A dry run makes this one read,
as it makes the audience lookup, so that its plan predicts the real verdict.

A held write raises ``correspond.errors.NeedsApproval`` with the categories (never the
text) in its details. On a real send, not a dry run, the held post also becomes a desk
item (:func:`pubcheck.hold.file_hold`), whose URL is in the details as ``desk_item``
(left out when no ``hold_repo`` is configured, since then there is no desk item to point at).
:func:`make_before_send` builds a check with other settings or another ``hold``.

**Approval pages.** The caller may keep a held write and show it for the owner's
approval, as a card with its text. When that text must not be shown as is (a credential
was found), this check sets ``card_text`` on the raised ``NeedsApproval``: the text as a
desk item would show it (:func:`pubcheck.hold.shown_text`). It is an attribute of the
exception, never a key of its details, which are copied into plans and logs. On a machine
where held writes are shown on an approvals page, name ``pubcheck.correspond:before_send_no_desk``
as the check there, so a hold is not filed twice (leaving ``hold_repo`` unset also works when
nothing else on the machine files desk items).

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
from collections.abc import Callable, Iterable, Mapping, Sequence
from email.utils import parseaddr
from typing import Any
from urllib.parse import unquote

from pubcheck.base import GITHUB_LOGIN, Budget, ascii_lower, log_event, text_hash
from pubcheck.base import settings as _settings
from pubcheck.core import Verdict
from pubcheck.core import check as _check
from pubcheck.hold import (
    NO_HOLD_REPO,
    WITHHELD,
    consume_approval,
    file_hold,
    hold_key,
    redact,
    shown_text,
)
from pubcheck.sources import repo_readership

WRITER = "correspond"
PUBLIC = "public"
NAMED, OPERATOR, ORG = "named", "operator", "org"
#: correspond's reader class for a GitHub repository whose collaborators it could not
#: list (its own constant when correspond is importable, this copy otherwise).
UNLISTED = "collaborators and team members the gh account cannot list"
#: The same for invitations it could not list (an invited person reads once they accept).
UNLISTED_INVITES = "invitations to the repository that the gh account cannot list (an invited person reads it once they accept)"
#: In the reader class of a GitHub repository every organisation of an enterprise reads.
INTERNAL = "(internal visibility)"
#: correspond's ``widening`` flag of an email to what may be a mailing list.
LIST = "list_expansion"
#: correspond's ``authority`` of a reader who was invited and has not accepted yet.
PENDING = "pending invitation"
HOUSE_WORDS = "a private repository of the operator's own organisations"
#: Seconds the house readership lookup may take (at most the configured budget); the check
#: that follows keeps its own full budget, whatever the lookup did.
HOUSE_LOOKUP_SECONDS = 4.0
#: The category of a credential finding, the built-in patterns' or the external scanner's.
CREDENTIAL = "credential"


def _github_constant(name: str, fallback: str) -> str:
    """correspond's GitHub adapter's constant ``name``, or ``fallback`` without correspond."""
    try:
        from correspond.channels import github
    except ImportError:
        return fallback
    return getattr(github, name, fallback)


def _unlisted() -> str:
    return _github_constant("UNLISTED_COLLABORATORS", UNLISTED)


def _scope(audience: Any) -> str:
    scope = getattr(audience, "scope", None)
    return str(getattr(scope, "value", scope) or "")


def _is_public(audience: Any) -> bool:
    """Public unless correspond computed a narrower scope; an audience it could not compute is public."""
    scope = getattr(audience, "scope", None)
    return scope is None or str(getattr(scope, "value", scope)) == PUBLIC


def _at(reader: Any, own: Iterable[str]) -> bool:
    """Whether the address of ``reader`` is one of ``own`` (``channel:address``, as the
    ``own_identities`` setting lists the operator's). GitHub is compared by login and an
    email by its address, whatever the case of ASCII letters; another channel by its own
    id for the account exactly, never by a handle, which somebody else may have taken.

    >>> R = lambda channel, id, handle: type("R", (), {
    ...     "channel": channel, "native_id": id, "handle": handle})()
    >>> own = ["github:octo", "email:octo@example.org", "slack:U01"]
    >>> [_at(r, own) for r in (R("github", "7", "Octo"), R("slack", "U01", "o"),
    ...     R("email", "Octo@Example.org", None))]
    [True, True, True]
    >>> [_at(r, own) for r in (R("github", "octo", "ada"), R("slack", "U02", "U01"),
    ...     R("telegram", "octo", "octo"))]
    [False, False, False]
    """
    channel = str(getattr(reader, "channel", "") or "")
    native, handle = (getattr(reader, k, None) for k in ("native_id", "handle"))
    address = {"github": handle, "email": native or handle}.get(channel, native)
    if not address:
        return False
    fold = ascii_lower if channel in ("github", "email") else str
    return fold(f"{channel}:{address}") in {
        fold(o) for o in own if o.startswith(f"{channel}:")
    }


def _is_own(reader: Any, own: Iterable[str]) -> bool:
    """Whether ``reader`` is the operator: correspond says so, or their address does."""
    return getattr(reader, "is_self", False) is True or _at(reader, own)


def _is_shared(audience: Any, own: Iterable[str] = ()) -> bool:
    """Read by others than the operator, but not public. Only ``operator`` is the operator
    alone for sure; ``named`` is too when correspond says nobody else reads it
    (``external is False``), when it is a GitHub repository whose readers were all
    listed, invitations included, and are one account (its owner, the operator writing to
    their own repository), or when all its readers were listed and are the operator's
    ``own`` addresses.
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
    >>> [_is_shared(A("named", readers=[R()], classes=[c])) for c in (UNLISTED, UNLISTED_INVITES)]
    [True, True]
    >>> M = type("M", (), {"channel": "email", "native_id": "me@example.org"})
    >>> [_is_shared(A("named", True, [M()]), own) for own in ((), ["email:me@example.org"])]
    [True, False]
    """
    scope = _scope(audience)
    if scope == OPERATOR:
        return False
    if scope != NAMED:
        return True
    external = getattr(audience, "external", None)
    readers = _readers(audience)
    own = tuple(own)
    if readers and _readers_listed(audience) and all(_is_own(r, own) for r in readers):
        return False
    if external is not None:
        return bool(external)
    listed = not _unlisted_classes(audience)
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


def _house_owner(ref: Any, owners: Sequence[str]) -> bool:
    """Whether ``ref`` is a ``github:`` conversation whose owner, a GitHub login, is one of
    ``owners`` (ASCII case-insensitive: a look-alike letter never matches).

    >>> class Ref: channel, id = "github", "Octo/app#3"
    >>> _house_owner(Ref(), ["octo"]), _house_owner(Ref(), ["acme"]), _house_owner(Ref(), [])
    (True, False, False)
    """
    owner = (_repo_of(ref) or "").split("/")[0]
    if not GITHUB_LOGIN.fullmatch(owner):
        return False
    return ascii_lower(owner) in {ascii_lower(str(o)) for o in owners}


def _has_pending(audience: Any) -> bool:
    """Whether a reader was invited and has not accepted yet."""
    pending = _github_constant("PENDING_INVITATION", PENDING)
    return any(
        str(getattr(r, "authority", None) or "") == pending for r in _readers(audience)
    )


def _org_without_invitations(audience: Any) -> bool:
    """Whether correspond's audience is an organisation's repository (scope ``org``) whose
    readers include no pending invitation, and whose collaborators and invitations were
    all listed. A user's repository is never one: every other reader of it is an outsider.

    >>> A = lambda scope, readers=(), classes=(): type(
    ...     "A", (), {"scope": scope, "readers": readers, "classes": classes})()
    >>> I = lambda authority=None: type("I", (), {"authority": authority})()
    >>> _org_without_invitations(A("org", [I(), I("member")]))
    True
    >>> [_org_without_invitations(a) for a in (A("named"), A("org", [I(PENDING)]),
    ...     A("org", classes=[UNLISTED]), A("org", classes=[UNLISTED_INVITES]))]
    [False, False, False, False]
    """
    if _scope(audience) != ORG or _has_pending(audience):
        return False
    return not _unlisted_classes(audience)


def _readers_listed(audience: Any) -> bool:
    """Whether a ``named`` or GitHub audience lists its readers well enough to judge it by
    them. A complete one does; an email does unless an address may be a mailing list
    (correspond never calls one complete, since a mailbox can forward); a GitHub repository
    does unless its collaborators or invitations could not be listed, or the whole
    enterprise reads it. Anything else may have a reader nobody listed.

    >>> R = lambda channel: type("R", (), {"channel": channel})()
    >>> A = lambda complete=False, readers=(), classes=(), widening=(): type("A", (), {
    ...     "complete": complete, "readers": readers, "classes": classes, "widening": widening})()
    >>> [_readers_listed(a) for a in (A(True), A(readers=[R("email")]), A(readers=[R("github")]))]
    [True, True, True]
    >>> [_readers_listed(a) for a in (A(), A(readers=[R("gdrive")]),
    ...     A(readers=[R("email")], widening=[LIST]),
    ...     A(readers=[R("github")], classes=[UNLISTED_INVITES]),
    ...     A(readers=[R("github")], classes=[f"every member {INTERNAL}"]))]
    [False, False, False, False, False]
    """
    if getattr(audience, "complete", False) is True:
        return True
    channels = {str(getattr(r, "channel", "")) for r in _readers(audience)}
    if channels == {"email"}:
        return LIST not in (getattr(audience, "widening", ()) or ())
    internal = any(INTERNAL in str(c) for c in getattr(audience, "classes", ()) or ())
    return channels == {"github"} and not internal and not _unlisted_classes(audience)


def _readers(audience: Any) -> list:
    return list(getattr(audience, "readers", ()) or ())


def _unlisted_classes(audience: Any) -> set[str]:
    """The reader classes of ``audience`` that say GitHub's collaborators or invitations were not listed."""
    classes = {str(c) for c in getattr(audience, "classes", ()) or ()}
    return classes & {
        _unlisted(),
        _github_constant("UNLISTED_INVITATIONS", UNLISTED_INVITES),
    }


def _addresses(reader: Any) -> set[str]:
    values = (getattr(reader, "native_id", None), getattr(reader, "handle", None))
    return {ascii_lower(str(v)) for v in values if v}


def _copied(draft: Any) -> set[str]:
    """The email addresses ``draft`` is copied to (Cc, Bcc, and those it notifies)."""
    named = [a for k in ("cc", "bcc", "notify") for a in getattr(draft, k, ()) or ()]
    return {ascii_lower(parseaddr(str(a))[1]) for a in named if "@" in str(a)[1:]}


def _recipients(target: str, draft: Any) -> set[str] | None:
    """The addresses an email ``draft`` to ``target`` goes to, which are all its readers;
    ``None`` for another channel, or with no draft to say.

    >>> D = lambda **kw: type("D", (), kw)()
    >>> sorted(_recipients("email:ada%2Bx@example.org?folder=x", D(cc=["Bram <bram@example.org>"])))
    ['ada+x@example.org', 'bram@example.org']
    >>> _recipients("github:a/b", D()), _recipients("email:ada@example.org", None)
    (None, None)
    """
    channel, _, place = target.partition(":")
    if channel != "email" or draft is None:
        return None
    return {ascii_lower(unquote(place.partition("?")[0]))} | _copied(draft)


def _may_be_a_list(address: str) -> bool:
    """Whether correspond would say that ``address`` may be a mailing list: then others
    may read it, whoever owns it. An answer it cannot give is a yes."""
    try:
        from correspond.channels import mail

        lists = mail._csv(mail.value(mail.NAME, "lists"))
        return bool(mail._list_reason(address, lists))
    except Exception:  # noqa: BLE001 - fail closed
        return True


# correspond reuses a conversation's audience for a while, whatever the next draft's
# copies are, so an audience may lack a reader of this draft, or have one it does not go to.


def _unjudged(target: str, draft: Any, audience: Any, own: Iterable[str] = ()) -> bool:
    """Whether ``draft`` goes to an email address that is not among the audience's readers,
    nor one of the operator's ``own`` that nobody else can be behind.

    >>> R = lambda handle: type("R", (), {"channel": "email", "native_id": handle, "handle": handle})()
    >>> A = lambda *handles: type("A", (), {"readers": [R(h) for h in handles]})()
    >>> D = lambda **kw: type("D", (), kw)()
    >>> ada = "email:ada@example.org"
    >>> _unjudged(ada, D(cc=["Ada <Ada@example.org>"]), A("ada@example.org"))
    False
    >>> _unjudged(ada, D(bcc=["bram@example.org"]), A("ada@example.org"))
    True
    >>> _unjudged(ada, D(), A("bram@example.org")), _unjudged(ada, None, A())
    (True, False)
    """
    known = {a for r in _readers(audience) for a in _addresses(r)}
    goes_to = _recipients(target, draft)
    missing = (_copied(draft) if goes_to is None else goes_to) - known
    return any(a not in _own_mail(own) or _may_be_a_list(a) for a in missing)


def _own_mail(own: Iterable[str]) -> set[str]:
    """The email addresses among ``own``."""
    return {ascii_lower(o.partition(":")[2]) for o in own if o.startswith("email:")}


def disclosure_audience(
    target: str,
    audience: Any,
    *,
    draft: Any = None,
    operator: str | None = None,
    own_identities: Iterable[str] = (),
) -> dict:
    """``audience`` as the record :func:`pubcheck.check` takes, so that a reader nobody
    could list, or may not know, is never assumed cleared.

    - The scope is kept, except that it becomes ``public`` (every unlisted reader a
      stranger) when a ``named`` audience, or a GitHub repository, has readers correspond
      could not list, or the draft goes to an address the audience does not have. A
      group's or an organisation's unlisted members are judged at the clearance recorded
      for it.
    - A reader of an email this draft does not go to (an earlier draft's copy) is left out.
    - ``operator`` (the GitHub login of ``private_owner``) and ``own_identities``
      (``channel:address``, the setting) are marked ``is_self``, listed or
      not: nothing is held back from them, and their own name is on the post anyway.
    - ``readers_know_each_other`` lets the readers' own names through. It is false when one
      is hidden from the others (a Bcc address but the operator's, an invitation not
      accepted yet), or when
      the scope became ``public``: a reader nobody could list may not know them either.

    >>> R = lambda **kw: type("R", (), {"channel": "github", "native_id": "1", **kw})()
    >>> A = lambda **kw: type("A", (), {"scope": "org", "classes": (), **kw})()
    >>> d = disclosure_audience("github:acme/app#1", A(readers=[R(handle="Me"), R(handle="ada")]), operator="me")
    >>> d["scope"], [(r["handle"], r["is_self"]) for r in d["readers"]], d["readers_know_each_other"]
    ('org', [('Me', True), ('ada', False)], True)
    >>> d = disclosure_audience("github:acme/app#1", A(readers=[R(handle="ada")], classes=[UNLISTED]))
    >>> d["scope"], d["readers_know_each_other"]
    ('public', False)
    >>> d = disclosure_audience("github:acme/app#1", A(readers=[R(handle="ada", authority=PENDING)]))
    >>> d["readers_know_each_other"]
    False
    >>> mail = [R(channel="email", native_id=f"{n}@example.org") for n in ("ada", "me")]
    >>> d = disclosure_audience("email:ada@example.org", A(scope="named", readers=mail),
    ...     own_identities=["email:me@example.org"])
    >>> [(r["native_id"], r["is_self"]) for r in d["readers"]]
    [('ada@example.org', False), ('me@example.org', True)]
    """
    own = [f"github:{operator}"] if operator else []
    own += [o for o in own_identities if ascii_lower(o) not in map(ascii_lower, own)]
    readers, scope = _readers(audience), _scope(audience)
    goes_to = _recipients(target, draft)
    if goes_to is not None:
        readers = [r for r in readers if _addresses(r) & goes_to]
    on_github = target.startswith("github:")
    unlisted = (scope == NAMED or on_github) and not _readers_listed(audience)
    if unlisted or _unjudged(target, draft, audience, own):
        scope = PUBLIC
    blind = {ascii_lower(parseaddr(str(a))[1]) for a in getattr(draft, "bcc", ()) or ()}
    hidden = scope == PUBLIC or bool(blind - _own_mail(own)) or _has_pending(audience)

    def record(reader) -> dict:
        return {
            "channel": str(getattr(reader, "channel", "") or ""),
            "handle": str(getattr(reader, "handle", None) or "") or None,
            "native_id": str(getattr(reader, "native_id", None) or "") or None,
            "is_self": _is_own(reader, own),
        }

    listed = [record(r) for r in readers]
    for identity in own:
        if not any(_at(r, [identity]) for r in readers):
            channel, _, address = identity.partition(":")
            who = {"handle": address}
            if channel not in ("github", "email"):
                # an id: as a handle it would let that name through in a text
                who = {"handle": None, "native_id": address}
            listed.append({"channel": channel, **who, "is_self": True})
    return {
        "ref": target,
        "scope": scope,
        "complete": bool(readers) and getattr(audience, "complete", False) is True,
        "readers": listed,
        "readers_know_each_other": not hidden,
    }


def is_house_readership(facts: Mapping | None, slug: str) -> bool:
    """Whether a :func:`pubcheck.sources.repo_readership` answer for ``slug`` makes a house
    target: about ``slug`` itself (GitHub follows a transfer or a rename to another owner),
    private (not internal), owned by an organisation, no outside collaborator.

    >>> f = {"name_with_owner": "acme/vault", "visibility": "PRIVATE",
    ...      "in_organization": True, "outside_collaborators": 0}
    >>> is_house_readership(f, "Acme/vault"), is_house_readership(f, "other/vault")
    (True, False)
    >>> is_house_readership({**f, "visibility": "INTERNAL"}, "acme/vault")
    False
    >>> is_house_readership(None, "acme/vault")
    False
    """
    if not isinstance(facts, Mapping):
        return False
    name, outsiders = facts.get("name_with_owner"), facts.get("outside_collaborators")
    return (
        isinstance(name, str)
        and ascii_lower(name) == ascii_lower(str(slug))
        and facts.get("visibility") == "PRIVATE"
        and facts.get("in_organization") is True
        and type(outsiders) is int  # not a bool, which would equal 0
        and outsiders == 0
    )


def card_text(verdict: Verdict, text: str, title: str | None = None) -> str | None:
    """What an approvals card may show in place of a held draft's text, or ``None`` when
    the text may be shown as is (no credential was found).

    With a credential found, it is the text as a desk item would show it
    (:func:`pubcheck.hold.shown_text`: redacted, or withheld whole when the external
    scanner found it). The title is not part of it (the caller shows the title itself),
    but a credential-shaped title withholds the whole text too, rather than trusting what
    else the patterns would have found.

    >>> token = "ghp_" + "A1" * 18
    >>> v = Verdict("flag", findings=[("credential", "github_token")])
    >>> card_text(v, "use " + token)
    'use [credential redacted: github_token]'
    >>> card_text(v, "fine", title="about " + token) == WITHHELD
    True
    >>> card_text(Verdict("flag", findings=[("mention", "@octocat")]), "hi @octocat") is None
    True
    """
    if CREDENTIAL not in verdict.categories:
        return None
    if title and redact(title) != title:
        return WITHHELD
    return shown_text(verdict, text)


def _desk_item(filed: Mapping) -> str | None:
    """The ``desk_item`` detail for :func:`pubcheck.hold.file_hold`'s answer, or ``None``
    when there is no desk item to speak of (no ``hold_repo`` is configured).

    >>> _desk_item({"filed": True, "url": "https://desk/1"})
    'https://desk/1'
    >>> _desk_item({"filed": False, "reason": "gh is not installed"})
    'not filed: gh is not installed'
    >>> _desk_item({"filed": False, "reason": NO_HOLD_REPO}) is None
    True
    """
    if filed.get("filed") is False and filed.get("reason") == NO_HOLD_REPO:
        return None
    return filed.get("url") or f"not filed: {filed.get('reason')}"


def make_before_send(
    *,
    config: Mapping | None = None,
    hold: Callable[..., dict] = file_hold,
    check: Callable = _check,
    readership: Callable[..., Mapping | None] = repo_readership,
) -> Callable[..., None]:
    """A correspond ``before_send`` check; ``config`` overrides pubcheck's settings (``hold_repo``…).

    ``readership`` answers who may read a repository (``repo_readership(slug, *, budget)``),
    asked only for a would-be house target, dry run or not, within its own
    ``HOUSE_LOOKUP_SECONDS``; an error in it is no answer (not house).
    """

    def asked(slug, conf) -> Mapping | None:
        lookup = Budget(min(HOUSE_LOOKUP_SECONDS, conf["budget_seconds"]))
        try:
            return readership(slug, budget=lookup)
        except Exception:  # a lookup that cannot answer is no answer: checked as shared
            return None

    def house_target(ref, audience, conf) -> bool:
        """The house conditions after the audience was found shared, cheapest first."""
        slug = _repo_of(ref)
        return (
            _house_owner(ref, conf["house_owners"])
            and _org_without_invitations(audience)
            and is_house_readership(asked(slug, conf), slug)
        )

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
        own = conf["own_identities"]
        shared = not _is_public(audience) and (
            _is_shared(audience, own)
            or _unjudged(target, draft, audience, own)
            or bool(review)
        )
        if not unknown and not _is_public(audience) and not shared:
            return None
        # a review target is always held, and an unknown config may hide one: never house
        house = (
            shared and not review and not unknown and house_target(ref, audience, conf)
        )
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
                budget=(config or {}).get("budget_seconds"),  # whatever the lookup did
                audience=disclosure_audience(
                    target,
                    audience,
                    draft=draft,
                    operator=conf["private_owner"],
                    own_identities=own,
                )
                if shared
                else None,
                # the owners that made it a house are the ones the detector excuses
                **(
                    {"house": True, "house_owners": conf["house_owners"]} if house else {}
                ),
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
            desk_item = _desk_item(filed)
            if desk_item is not None:
                details["desk_item"] = desk_item
        audience_words = "a shared audience" if shared else "a public audience"
        if house:
            audience_words = HOUSE_WORDS
        if review:
            audience_words = f"a conversation the owner reads first ({review})"
        why = (
            f"held for review: {', '.join(verdict.categories)} in a post to {audience_words}"
            if verdict.decision == "flag"
            else f"held: the publication check is unavailable ({verdict.reason})"
        )
        error = NeedsApproval(why, **details)
        shown = card_text(verdict, text, title)
        # an attribute, never a detail: details are copied into plans and logs
        if shown is not None:
            error.card_text = shown
        raise error

    return before_send


#: The check correspond's config names: ``before_send = "pubcheck.correspond:before_send"``.
before_send = make_before_send()


def _no_desk_item(*_args, **_kwargs) -> dict:
    """The ``hold`` of :data:`before_send_no_desk`: files nothing, as if no ``hold_repo`` were configured."""
    return {"filed": False, "reason": NO_HOLD_REPO}


#: The same check for a caller that shows held writes itself (an approvals page):
#: ``before_send = "pubcheck.correspond:before_send_no_desk"``. A hold files no desk item,
#: whatever ``hold_repo`` says, so one hold is in one place.
before_send_no_desk = make_before_send(hold=_no_desk_item)
