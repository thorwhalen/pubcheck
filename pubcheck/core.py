"""The check: is this text fit for the repo it is about to be published to?

:func:`check` is the one entry point every writer calls (the Claude Code hook through the
CLI, correspond's ``before_send``, hatchway through the CLI). It answers a :class:`Verdict`:

- ``pass``: a private target (nothing is scanned), or nothing found;
- ``flag``: a detector found something; the text must not be published as is;
- ``unavailable``: the check could not be made. For an **unattended** writer (nobody
  reads the post before it goes out) that is a missing registry, a lookup out of time, or
  any error; such a writer must hold the text, never post it. An attended writer proceeds
  without the registry (the gap is logged), and only an error makes the check unavailable;
- ``override``: found something, but the author gave a reason to publish anyway (the
  hook's ``# public-text-ok: <reason>``); logged with the reason.

An unknown visibility (offline, no ``gh``, no such repo, no repo named) is public.

A **shared** target is private but read by people other than the operator (a private
repository with outside collaborators, an organisation's repository): ``shared=True``
checks it with :data:`~pubcheck.detectors.SHARED_DETECTORS`, which leave out what such
readers are meant to see (the operator's relation to them) and keep what they are not
(credentials, session links, the operator's other private work and paths, @mentions when
unattended, and names of people and organisations that one of them may not see). Which
names depends on who reads: ``audience`` says so, and without it the readers are unknown
and every name a public reader may not see is withheld, except the target's own
organisation's.

>>> check("the owner asked; ping @octocat", repo="o/r", shared=True, unattended=False, log=False).decision
'pass'
>>> check("token ghp_" + "A1" * 18, repo="o/r", shared=True, unattended=False, log=False).categories
['credential']

A **house** target is private and read only by members of the operator's own
organisations: ``house=True`` checks it as a shared one, but with
:data:`~pubcheck.detectors.HOUSE_DETECTORS` (another owner's private repositories,
credentials, and @mentions when unattended), since its readers may see references to the
operator's own private work (``house_owners``, passed with the call, names whose).

>>> check("details are in the private notes", repo="o/r", house=True, log=False).decision
'pass'

>>> v = check("A neutral release note.", repo="o/r", public=True, log=False)
>>> v.decision, v.exit_code
('pass', 0)
>>> v = check("As the owner asked, we fixed it.", repo="o/r", public=True, log=False)
>>> v.decision, v.categories, v.exit_code
('flag', ['owner-relation'], 1)
>>> check("the owner asked", repo="o/r", public=False, log=False).decision
'pass'
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import time

from pubcheck.base import MAX_TEXT, SLOW_CHECK, Budget, log_event, settings, text_hash
from pubcheck.detectors import (
    DETECTORS,
    HOUSE_DETECTORS,
    HOUSE_UNATTENDED_DETECTORS,
    SCANNER_TIMEOUT,
    SHARED_DETECTORS,
    SHARED_UNATTENDED_DETECTORS,
    UNATTENDED_DETECTORS,
    Finding,
    dictionary_words,
    findings,
    names_term,
)
from pubcheck.sources import (
    audience_vocabulary,
    cached_visibility,
    companion_exists,
    gh_repo_view,
    look_up_named,
    lookup_visibility,
    origin,
    own_repositories,
    terms_for,
    without_own_organisations,
)

EXIT_CODES = {"pass": 0, "override": 0, "flag": 1, "unavailable": 2}

#: One line per category, for the author who has to reword.
HINTS = {
    "registry": "names a person or org from the owner's acquaint records that its readers may not see",
    "owner-relation": 'relays the owner\'s own preferences, corrections or relations ("the operator stated", "my agents")',
    "private-ref": "points at a private repo, working folder or local path",
    "private-doc-ref": "points a reader at a private document (a digest, notes, a tracker) they cannot open",
    "session-link": "carries a Claude session link (strip it)",
    "person-profile": "describes a real person in detail (family, age, home, tastes): invent one instead",
    "credential": "carries a credential-shaped string (a token, a key, a password in a URL)",
    "mention": "@mentions someone, which notifies them: posting it is messaging them",
}


@dataclass
class Verdict:
    """What the check decided about one text, and why; :meth:`to_json` never holds the text."""

    decision: str
    repo: str = ""
    visibility: str = "unknown"  # public | shared | house | private | unknown
    findings: list[Finding] = field(default_factory=list)
    registry: str = "skipped"  # available | unavailable | skipped
    unattended: bool = False
    destination: str | None = None
    reason: str | None = None
    text_hash: str = ""

    @property
    def categories(self) -> list[str]:
        """The categories found, sorted, each once."""
        return sorted({c for c, _ in self.findings})

    @property
    def exit_code(self) -> int:
        """0 pass (or override), 1 flag, 2 unavailable."""
        return EXIT_CODES[self.decision]

    @property
    def held(self) -> bool:
        """Whether a writer must hold the text instead of publishing it."""
        return self.decision in ("flag", "unavailable")

    def to_json(self, *, terms: bool = False) -> dict:
        """The verdict as JSON: categories, never the text; the matched terms only on request."""
        out = {
            "decision": self.decision,
            "repo": self.repo,
            "visibility": self.visibility,
            "categories": self.categories,
            "registry": self.registry,
            "unattended": self.unattended,
            "destination": self.destination,
            "reason": self.reason,
            "text_hash": self.text_hash,
        }
        if terms:
            out["findings"] = [list(f) for f in self.findings]
            out["explain"] = self.explain()
        return out

    def explain(self) -> str:
        """For the author: what was found, by category, and where the private context goes."""
        if self.decision == "unavailable":
            return f"The publication check could not be made ({self.reason}), so nothing is published."
        if not self.findings:
            if self.visibility == "private":
                return f"{self.repo} is private: nothing is scanned."
            if self.registry == "unavailable":
                return "Nothing found (the name registry was unavailable, so names were not checked)."
            return "Nothing found."
        house = self.visibility == "house"
        shared = self.visibility == "shared"
        if house:
            lines = [
                f"{self.repo or 'this conversation'} is read by members of your own "
                "organisations, and the text:"
            ]
        elif shared:
            lines = [
                f"{self.repo or 'this conversation'} is read by others than you, and the text:"
            ]
        else:
            where = self.repo or "an unknown (so presumed public) repo"
            lines = [f"{where} is public, and the text:"]
        for cat in self.categories:
            found = ", ".join(repr(t) for c, t in self.findings if c == cat)
            lines.append(f"- {HINTS.get(cat, cat)}: {found}")
        if house:
            lines.append(
                "Its readers may see your own private work, not another owner's private "
                "repositories nor credentials, nor be notified unasked. Take those out."
            )
            return "\n".join(lines)
        lines.append(
            "Its readers may see the shared work, not the names of others you work with, "
            "credentials, session links, your other private work or paths, nor be notified "
            "unasked. Take those out, or post "
            f"them in {self.destination or 'a private repo'}."
            if shared
            else "Public repos carry only what any user of the package could read. Reword it "
            "generically (the rule, the fix, the failing case), and put the incident and the "
            f"owner's own context in {self.destination or 'a private repo'}."
        )
        return "\n".join(lines)


def destination(
    repo: str, cache: dict, *, budget: Budget, config: Mapping | None = None
) -> str:
    """Where the private context goes: the repo's private companion, else ``private_issues``."""
    s = settings(config)
    name = repo.split("/")[-1] if repo else ""
    if name and s["private_owner"]:
        companion = f"{s['private_owner']}/_{name.lstrip('_')}"
        if companion_exists(companion, cache, budget=budget):
            return f"the private companion `{companion}`"
    if s["private_issues"]:
        return f"`{s['private_issues']}`, titled `[{repo or 'owner/repo'}] …`"
    return "a private repo"


def _unattended_gaps(conf: Mapping, *, house: bool = False) -> list[str]:
    """What an unattended check needs and lacks: the operator's settings, a word list
    (only the registry's names use it, so a house check does not need one)."""
    gaps = []
    if not conf.get("private_owner"):
        gaps.append("no private_owner setting (the operator's config file is missing)")
    if not house and not dictionary_words():
        gaps.append("no system word list (install one, e.g. the wamerican package)")
    return gaps


def detector_context(repo, *, conf: Mapping, cache: Mapping, vocab) -> dict:
    """What the detectors know of a post to the public repository ``repo``: from the settings
    ``conf``, the visibility ``cache`` and the registry's rows ``vocab``.

    >>> ctx = detector_context("o/r", conf=settings(), cache={"o/x": True}, vocab=[])
    >>> ctx["private_slugs"], ctx["audience"], ctx["terms"]
    (['o/x'], 'public', [])
    """
    return {
        "repo": repo or "",
        "terms": terms_for(vocab, repo),
        "private_slugs": [s for s, p in cache.items() if p],
        "public_slugs": [s for s, p in cache.items() if p is False],
        "private_owner": conf["private_owner"],
        "private_patterns": conf["private_patterns"],
        "audience": "public",
        "settings": conf,
    }


def check(
    text: str,
    *,
    repo: str | None = None,
    title: str | None = None,
    more: Sequence[str] = (),
    unattended: bool = False,
    public: bool | None = None,
    shared: bool = False,
    house: bool = False,
    house_owners: Sequence[str] = (),
    audience: Mapping | None = None,
    surface: str = "text",
    override: str | None = None,
    repo_dir: str | None = None,
    detectors: Sequence | None = None,
    budget: float | None = None,
    writer: str = "pubcheck",
    log: bool = True,
    context: Mapping | None = None,
    named_private: Iterable[str] | None = None,
) -> Verdict:
    """Check ``text`` (and ``title``) for publication to ``repo``; never raises.

    ``more`` are other strings published with it (labels, a category, file names, the
    people a post notifies as ``@login``). ``public`` skips the visibility lookup when the
    caller already knows (correspond's audience). ``shared`` says the target is private
    but read by others than the operator (it implies a known, non-public visibility):
    :data:`~pubcheck.detectors.SHARED_DETECTORS` run. ``audience`` says who its readers
    are, as :func:`pubcheck.correspond.disclosure_audience` writes them (see
    :func:`~pubcheck.sources.audience_vocabulary`): the names one of them may not see are
    withheld. Without it the readers are unknown, and the names withheld are those a public
    reader may not see. It is ignored unless ``shared``, and for a ``house``.
    ``house`` says the target is private and read only by members of the operator's own
    organisations (the caller has made sure of it, as correspond's ``before_send`` does):
    it is checked as ``shared`` is (and implies it), but with
    :data:`~pubcheck.detectors.HOUSE_DETECTORS` (no names, so no registry is needed), and
    the verdict's visibility is ``"house"``. ``house_owners`` are the owners whose private repositories a house post
    may name (the caller's, which made it a house; none by default, so a house check
    with no owners excuses no repository). ``public`` with ``shared`` or ``house`` is a
    ``ValueError``. ``repo_dir`` names a checkout whose
    ``origin`` is the target when ``repo`` is not given. ``detectors`` defaults by
    ``unattended``. ``override`` is ignored when ``unattended``: nobody is there to give a
    reason. ``context`` adds fields to the log event (a session id, a tool name), never text.

    An unattended check asks GitHub for the visibility instead of trusting a cached
    "private" (a repo made public today must not pass unscanned), asks about the
    repositories the text names that this machine never looked up (a few, see
    :func:`~pubcheck.sources.look_up_named`; a caller that has asked already, as
    :mod:`pubcheck.diff` does once for a whole change, passes the private ones as
    ``named_private`` and nothing is asked), and holds a text longer than ``MAX_TEXT`` as
    unavailable.
    """
    if shared and public:
        raise ValueError("a target is public or shared, not both: pass one")
    if house and public:
        raise ValueError("a target is public or house, not both: pass one")
    shared = shared or house
    started = time.monotonic()
    conf = settings({"budget_seconds": budget})
    b = Budget(conf["budget_seconds"])
    verdict = _judge(
        text,
        b=b,
        conf=conf,
        repo=repo,
        title=title,
        more=more,
        unattended=unattended,
        public=public,
        shared=shared,
        house=house,
        house_owners=tuple(house_owners) if house else (),
        readers=audience,
        surface=surface,
        override=override,
        repo_dir=repo_dir,
        detectors=detectors,
        named_private=named_private,
        writer=writer,
        log=log,
        context=context,
    )
    elapsed = time.monotonic() - started
    _SLOW_KEYS = {
        "writer",
        "event",
        "surface",
        "repo",
        "decision",
        "seconds",
        "budget",
        "lookups",
    }
    if log and (b.strained or elapsed > SLOW_CHECK):
        log_event(
            writer=writer,
            event="slow_check",
            surface=surface,
            repo=verdict.repo,
            decision=verdict.decision,
            seconds=round(elapsed, 2),
            budget=conf["budget_seconds"],
            lookups=b.report(),
            **{k: v for k, v in (context or {}).items() if k not in _SLOW_KEYS},
        )
    return verdict


def _judge(
    text,
    *,
    b: Budget,
    conf: Mapping,
    repo,
    title,
    more,
    unattended,
    public,
    shared,
    house,
    house_owners,
    readers,
    surface,
    override,
    repo_dir,
    detectors,
    named_private,
    writer,
    log,
    context,
) -> Verdict:
    """:func:`check`'s decision, its lookups inside ``b``; ``house`` comes with ``shared``."""
    audience = "house" if house else "shared" if shared else "public"
    texts = [t for t in (title, text, *more) if t]
    verdict = Verdict(
        "pass", repo=repo or "", unattended=unattended, text_hash=text_hash(*texts)
    )

    def logged(decision_name, **extra):
        if log:
            log_event(
                writer=writer,
                surface=surface,
                repo=verdict.repo,
                decision=decision_name,
                categories=verdict.categories,
                unattended=unattended,
                text_hash=verdict.text_hash,
                **extra,
                **dict(context or {}),
            )
        return verdict

    try:
        cache = cached_visibility()
        remote = None
        if not repo and repo_dir:
            repo, remote = origin(repo_dir, budget=b)
            verdict.repo = repo or ""
        if shared:
            private = False  # read by others: checked, with the shared detectors
        elif public is not None:
            private = not public
        elif not repo:
            private = None
        elif unattended:
            private = gh_repo_view(repo, budget=b)  # fresh: never a cached "private"
            private = private if isinstance(private, bool) else None
        else:
            private = lookup_visibility(repo, cache, budget=b, remote=remote)
        if private is True:
            verdict.visibility = "private"
            return verdict
        verdict.visibility = (
            audience if shared else "public" if private is False else "unknown"
        )
        missing = _unattended_gaps(conf, house=house) if unattended else []
        if missing:
            verdict.decision = "unavailable"
            verdict.reason = "not set up for an unattended writer: " + "; ".join(missing)
            return logged("unavailable", reason=verdict.reason)
        if unattended and sum(len(t) for t in texts) > MAX_TEXT:
            verdict.decision = "unavailable"
            verdict.reason = (
                f"the text is longer than {MAX_TEXT} characters, which is not checked"
            )
            return logged("unavailable", reason=verdict.reason)
        if house or not texts:  # its detectors look for no names
            vocab, available = [], True
        else:
            vocab, available = audience_vocabulary(
                readers if shared else None,
                budget=b,
                named=lambda term: any(names_term(t, term) for t in texts),
            )
            verdict.registry = "available" if available else "unavailable"
        if unattended and named_private is None:  # never looked up is no reason to pass
            named_private, unanswered = look_up_named(
                texts,
                cache,
                budget=b,
                owners=[conf["private_owner"]] if conf["private_owner"] else (),
                skip_owners=house_owners,
                target=repo,
                reserve=SCANNER_TIMEOUT if conf["credential_scanner"] else 0.0,
            )
            if unanswered and log:
                log_event(
                    writer=writer,
                    event="named_lookup_gap",
                    surface=surface,
                    unanswered=unanswered,
                )
        if shared and vocab and available:  # after the lookup, whose time it may not take
            vocab = without_own_organisations(
                vocab,
                readers,
                logins=conf["own_organisations"],
                texts=texts,
                budget=b,
            )
        ctx = {
            **detector_context(repo, conf=conf, cache=cache, vocab=vocab),
            "surface": surface,
            "own_repositories": own_repositories(readers, cache, repo) if shared else (),
            "named_private": named_private or (),
            "unattended": unattended,
            "audience": audience,
            "house_owners": house_owners,
            "budget": b,
        }
        if detectors is None and house:
            detectors = HOUSE_UNATTENDED_DETECTORS if unattended else HOUSE_DETECTORS
        elif detectors is None and shared:
            detectors = SHARED_UNATTENDED_DETECTORS if unattended else SHARED_DETECTORS
        elif detectors is None:
            detectors = UNATTENDED_DETECTORS if unattended else DETECTORS
        verdict.findings = findings(texts, ctx, detectors=detectors)
    except Exception as error:  # a check that cannot judge holds the text
        # the type only: an error's message can echo the text
        verdict.decision, verdict.reason = (
            "unavailable",
            f"the check failed ({type(error).__name__})",
        )
        return logged("unavailable", reason=verdict.reason)
    if not verdict.findings:
        if not available and unattended:
            verdict.decision = "unavailable"
            verdict.reason = "the acquaint registry is unavailable, or a record in it could not be read, and nobody reads this before it goes out"
            return logged("unavailable", reason=verdict.reason)
        if not available:
            logged("registry-unavailable")
        return verdict
    if override and override.strip() and not unattended:
        verdict.decision = "override"
        return logged("override", reason=override.strip())
    verdict.decision = "flag"
    try:
        verdict.destination = destination(repo or "", cache, budget=b)
    except Exception:
        verdict.destination = "a private repo"
    return logged("block")
