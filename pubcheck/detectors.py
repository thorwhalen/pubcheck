"""The detectors: what in a text a public reader may not see.

A detector is a callable ``(text, ctx) -> [(category, term)]``. ``ctx`` carries what the
check knows about the post: ``repo`` (the target), ``surface`` (``git commit``, ``gh issue
create``, ``correspond send``…), ``terms`` (the registry's terms for that repo) and
``private_slugs`` (repos known to be private). Whitespace is normalised before a detector
runs, so a name wrapped across lines still matches; an external scanner gets the
lines too. ``term`` is what a local author needs to reword the text; it never
leaves the machine (the CLI prints it only with ``--terms``, and the log never holds it).
A credential's term is its pattern name, never the secret.

- ``registry``: a term of an acquaint record the target's readers may not see;
- ``owner-relation``: "the operator stated", "the owner's preference", "my agents"…
  (text inside double quotes, curly quotes or backticks is skipped: a quoted phrase is an
  example, not a claim);
- ``private-ref``: a repo known to be private, by slug, or, posting to a public repo, by
  its bare name when that name is distinctive (:func:`private_repo_names`; the setting
  ``public_names`` lists names that are public anyway), a private companion
  (``<private_owner>/_<name>``), this machine's home folder, and the operator's
  ``private_patterns`` (``ctx["private_patterns"]``, from the settings);
- ``private-doc-ref``: a pointer to something only the owner can open ("see the owner
  digest", "in the private notes", "the internal tracker");
- ``session-link``: ``claude.ai/code/session_…`` (not on commits, whose session links a
  commit hook strips);
- ``credential``: a credential-shaped string (:func:`openloops.egress.find_credentials`),
  and, when the operator sets ``credential_scanner``, what that external scanner finds
  (:func:`scanner_credential`);
- ``person-profile``: a passage that describes a person: several different kinds of
  personal detail (a relative, an age, where they were born or live, school or friends,
  what they like, their name) close together. It needs no registry, so it sees somebody
  nobody recorded; one detail alone never counts (:func:`person_profile`);
- ``mention``: an ``@login`` or ``@org/team`` outside code, which notifies a person:
  sending it is messaging them. Only in :data:`UNATTENDED_DETECTORS`, since an attended
  author chose to notify.

A **shared** target (private, but read by others than the operator: outside collaborators,
an organisation) gets :data:`SHARED_DETECTORS`: its readers may see the work they share, so
``owner-relation`` does not run. ``registry`` runs on the names at least one of its readers
may not see (another client's, say), never the target's own organisation's. ``private-ref`` still
runs in full: any other private repo, even one of the same owner, may have readers the
target's do not (outside collaborators read one repository, not the organisation).
If the target is later made public, what was posted to it was checked only this far.

A **house** target (a private repository of one of the operator's own organisations, with
no outside collaborator and no pending invitation) gets :data:`HOUSE_DETECTORS`:
``private-ref``, house-aware, credentials, and @mentions when unattended. Its readers are
members of the operator's own organisations (``ctx["house_owners"]``, given with the call): a
reference to the operator's own private work, a session link, a private document or path
tells them only that it exists. So in a house post ``private-ref`` does not apply
``private_patterns`` nor this machine's paths, applies the companion pattern only when
``private_owner`` is not a house owner, and flags a private repository only when its owner
is not a house owner (a client's private work is not the house's to read). A credential
still grants access and a mention still notifies a person.

>>> findings(["As the owner asked, we fixed it"], {})
[('owner-relation', 'the owner asked')]
>>> findings(["ping @octocat about it"], {}, detectors=UNATTENDED_DETECTORS)
[('mention', '@octocat')]
>>> findings(["write to me@example.org or see `@octocat`"], {}, detectors=UNATTENDED_DETECTORS)
[]
"""

from __future__ import annotations

import getpass
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping
from functools import lru_cache
from pathlib import Path

from pubcheck.base import Budget, ascii_lower, log_event

Finding = tuple[str, str]
Detector = Callable[[str, Mapping], list]

DICTIONARY = "/usr/share/dict/words"
DICTIONARY_ENV = "PUBCHECK_DICTIONARY"  # another word list, one word per line
STOP_WORDS = frozenset(
    "admin bot candidate client contact dev hello info operator owner support team user".split()
)
MIN_TERM_LEN = 3
#: A private repo's bare name (no owner) shorter than this is too likely to be a word.
MIN_BARE_NAME_LEN = 5

_VERB = (
    r"(?:stated|states|said|says|asked|asks|wants|wanted|prefers|preferred|requested|"
    r"told|tells|instructed|insisted|corrected|decided|noticed|complained|approved|"
    r"objected|wrote|mentioned|pointed out)"
)
# "the user" is also ordinary product talk ("the user types a query"), so it gets the narrow lists.
_USER_VERB = r"(?:stated|asked|requested|instructed|insisted|corrected)"
_OWNER = r"(?:operator|owner)"
OWNER_RELATION = [
    re.compile(rf"\bthe {_OWNER} {_VERB}\b", re.I),
    re.compile(rf"\bthe user {_USER_VERB}\b", re.I),
    re.compile(r"\bper the (?:operator|owner)\b", re.I),
    re.compile(
        rf"\bthe {_OWNER}['’]s (?:preference|correction|request|instruction|feedback|words|"
        r"rule|decision|complaint|correspondence)s?\b",
        re.I,
    ),
    re.compile(
        r"\bthe user['’]s (?:preference|correction|instruction|feedback|rule)s?\b", re.I
    ),
    re.compile(r"\bmy (?:agents?|fleet|clients?)\b", re.I),
]
_PRIVATE_NOUN = (
    r"(?:digests?|notes|trackers?|docs?|documents?|memos?|handoffs?|ledgers?|"
    r"reports?|journals?|planning|backlog)"
)
#: A public text that sends its reader to something only the owner can open.
PRIVATE_DOC = [
    re.compile(
        rf"\b(?:the )?(?:owner|operator)['’]?s? (?:private |internal )?{_PRIVATE_NOUN}\b",
        re.I,
    ),
    re.compile(
        rf"\b(?:the |our |my )?(?:private|internal|confidential) {_PRIVATE_NOUN}\b", re.I
    ),
    re.compile(
        r"\b(?:the |our |my )?(?:private|internal) (?:issue )?(?:tracker|repo|channel)\b",
        re.I,
    ),
    re.compile(rf"\b(?:the )?(?:owner|operator) {_PRIVATE_NOUN}\b", re.I),
]
_KIN = (
    r"(?:(?:grand|step)?(?:father|mother|son|daughter|dad|mum|mom|parents?)|sisters?|"
    r"brothers?|siblings?|uncle|aunt|cousins?|nephew|niece|wife|husband)"
)
_WHO = r"(?:my|his|her|(?-i:[A-Z][a-z]+)['’]s|the (?:child|kid|girl|boy|student|learner)['’]s)"
_HE = r"(?:he|she)"
_IS = r"(?:['’]s| is| was)"
_NAME = r"(?-i:[A-Z][a-z]+)"
_AGE = r"(?:\d{1,2}|[a-z]+teen|five|six|seven|eight|nine|ten|eleven|twelve)(?![%.]?\d|%)"


#: What a record's field holds when it is a value and not the name of a type.
_TYPES = (
    r"(?:str|string|list|array|sequence|optional|union|any|text|date|datetime|field|dict|mapping"
    r"|map|set|tuple|int|integer|number|float|bool|boolean|object|variable|none|null)"
)
_VALUE = rf"""(?:\\?["'\[]|(?!{_TYPES}\b)(?-i:[A-Z]))"""
_DIGIT = r"""\\?["']?\d"""


def _key(names: str, value: str = _VALUE) -> str:
    """One field of a record (JSON, YAML, a dict, keyword arguments) that holds a value."""
    return rf"""(?P<key>)(?<![\w.])["']?(?:{names})\\?["']?\s*[:=]\s*(?={value})"""


#: The kinds of detail a description of a person is made of. Each counts once. "They" and "we"
#: are left out: in documentation they are files, tools and maintainers.
PROFILE_SIGNALS = {
    "relative": re.compile(
        rf"\b{_WHO} (?:\w+ )?{_KIN}\b|{_key('siblings?|brothers?|sisters?|mother|father')}",
        re.I,
    ),
    "age": re.compile(
        rf"\b{_AGE}[- ]years?[- ]olds?\b|\b(?:aged|{_HE}{_IS}|{_HE} turn(?:s|ed)) {_AGE}\b"
        rf"|\b{_NAME}(?:, {_AGE},| \({_AGE}\))"
        rf"|{_key('age|birth_?da(?:y|te)|date_of_birth|dob', _DIGIT)}",
        re.I,
    ),
    "place": re.compile(
        r"\b(?:born (?:in|on|at)|grew up in"
        rf"|(?:{_HE}|family|who) (?:\w+ )?live[sd]? (?:in|near|with)"
        rf"|{_NAME}(?:, {_AGE},| \({_AGE}\))? lives (?:in|near) {_NAME}|living (?:in|near) {_NAME})\b"
        rf"|{_key('city|town|home_?town|address|lives_in')}",
        re.I,
    ),
    "circle": re.compile(
        rf"\b(?:best friends?|{_WHO} (?:\w+ )?(?:friends?|school|classmates?|teacher|cat|dog)"
        rf"|goes to (?:\w+ )?school)\b|{_key('school|friends|best_friend|pets?|teacher')}",
        re.I,
    ),
    "taste": re.compile(
        rf"\b(?:(?:{_HE}|{_NAME}) (?:\w+ )?(?:loves?|likes?|enjoys?|hates?|plays|practi[cs]es)"
        rf"|(?:his|her) (?:favou?rite|hobb(?:y|ies)|interests?|passions?))\b"
        rf"|{_key('likes|hobb(?:y|ies)|interests|favou?rite_[a-z]+')}",
        re.I,
    ),
    "name": re.compile(
        r"\b(?:(?:his|her|my|whose) (?:\w+ )?(?:first |full |last |nick)?names? (?:is|are)"
        rf"|{_HE}{_IS} (?:called|named)|{_WHO} (?:\w+ )?{_KIN},? {_NAME}"
        rf"|{_NAME}(?:, {_AGE},| \({_AGE}\)))\b|{_key('(?:first_?|full_?)?name')}",
        re.I,
    ),
}
#: How many kinds of detail, within how many characters, make a description. With no age, or
#: with fields of a record among them, one more is asked for: a maintainer's own "about me" has a home, a family, a dog.
PROFILE_KINDS = 4
PROFILE_KINDS_WEAK = 5
PROFILE_WINDOW = 1500
#: The start of a commented line, taken out so that a sentence wrapped in a comment is whole.
_COMMENT = re.compile(r"\n[ \t]*(?:#+|//+|\*|>)[ \t]?")
#: The comment that excuses a line from a secret scanner.
_ALLOW = re.compile("(?:gitleaks|betterleaks):allow")
#: Lines between the two forms of a post: more than any scanner's rule reaches over.
_APART = "\n" * 20
_QUOTED = re.compile(r"```.*?```|\"[^\"]*\"|“[^”]*”|`[^`]*`", re.S)
_CODE = re.compile(r"```.*?```|`[^`]*`", re.S)

SESSION_LINK = re.compile(r"claude\.ai/code/session_\w+")
# GitHub logins: alphanumerics and single hyphens, up to 39; a team is @org/team. GitHub
# notifies after any non-word character, so only a word character (an address,
# me@example.org; a version, pkg@1.2) or another @ rules a mention out. A URL's /@name
# counts: holding it costs a review, missing it costs a notification.
MENTION = re.compile(
    r"(?<![\w@`])@([A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:/[A-Za-z0-9_.-]+)?)(?![\w-])"
)


@lru_cache(maxsize=1)
def _local_paths():
    """This machine's home folder and user name, as patterns (never other people's paths)."""
    out = []
    home = str(Path.home())
    if home not in ("", "/"):
        out.append(re.compile(rf"(?<![\w.]){re.escape(home)}(?=/|\b)"))
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    if user and user != "root":
        out += [re.compile(rf"(?<![\w.])/(?:Users|home)/{re.escape(user)}\b")]
    return out


@lru_cache(maxsize=1)
def dictionary_words() -> frozenset:
    """Lowercased words of the system dictionary; empty when the machine has none."""
    try:
        with open(
            os.environ.get(DICTIONARY_ENV) or DICTIONARY,
            encoding="utf-8",
            errors="ignore",
        ) as f:
            return frozenset(w.strip().lower() for w in f)
    except OSError:
        return frozenset()


def is_common(word: str) -> bool:
    """A stop word or a dictionary word (any case)."""
    return word.lower() in STOP_WORDS or word.lower() in dictionary_words()


@lru_cache(maxsize=4096)
def _term_pattern(term):
    body = r"\s+".join(re.escape(w) for w in term.split())
    single = len(term.split()) == 1
    if single and term.isalpha() and term.islower() and not dictionary_words():
        return re.compile(
            rf"(?<=[@/]){body}(?![\w-])", re.I
        )  # no dictionary: handles only
    flags = 0 if single and term[:1].isupper() and is_common(term) else re.I
    return re.compile(rf"(?<![\w-]){body}(?![\w-])", flags)


def _folded(text: str) -> str:
    """``text`` in one case, as a pattern that ignores case reads it.

    >>> _folded("OCTO/App") == _folded("octo/app"), _folded("\u0130\u0131") == "ii"
    (True, True)
    """
    return text.replace("\u0131", "i").replace("\u0130", "i").casefold()


def names_term(text: str, term: str) -> bool:
    """Whether ``text`` has ``term`` as :func:`registry` looks for it."""
    return bool(_term_pattern(term).search(text))


def registry(text, ctx):
    """The registry's terms for this repo (``ctx["terms"]``) found in the text.

    An organisation or a project may be named like the operator's own GitHub login: that
    term is not looked for in the name of a repository of theirs that is known to exist
    (``ctx["own_repositories"]``), alone or in its GitHub address.

    >>> ctx = {"terms": ["Octo"], "own_repositories": ["octo/app"]}
    >>> [registry(t, ctx) for t in ("see octo/app#2.", "https://github.com/octo/app.git")]
    [[], []]
    >>> [bool(registry(t, ctx)) for t in ("the Octo launch", "octo/wren", "octo/app2",
    ...     "clients/octo/app", "https://gitlab.com/octo/app", "octo/app.xlsx")]
    [True, True, True, True, True, True]
    """
    own: dict[str, list[str]] = {}
    for slug in ctx.get("own_repositories", ()):
        own.setdefault(slug.lower().partition("/")[0], []).append(slug.lower())

    def without_own_repositories(term):
        slugs = own.get(term.lower())
        return _repositories_pattern(tuple(slugs)).sub(" ", text) if slugs else text

    # the pattern of every term over a long text is slow: look first for its first word
    folded = _folded(text)
    return [
        ("registry", t)
        for t in ctx.get("terms", ())
        if _folded((t.split() or [""])[0]) in folded
        and names_term(without_own_repositories(t), t)
    ]


@lru_cache(maxsize=64)
def _repositories_pattern(slugs: tuple):
    """Any of ``slugs`` where it can only be the repository: not a longer path or name."""
    names = "|".join(re.escape(s) for s in sorted(slugs, key=len, reverse=True))
    # The name in ASCII only (no look-alike letter), what stands around it in any script:
    # an accented letter goes on with the word, written as one character or as two.
    return re.compile(
        r"(?:(?<![\w./:@-])(?:(?:www\.)?github\.com/|repo:)?"
        r"|(?<=//github\.com/)|(?<=//www\.github\.com/)|(?<=api\.github\.com/repos/)"
        r"|(?<=git@github\.com[:/]))"
        rf"(?a:(?:{names})(?:\.git)?)(?![\w\u0300-\u036f-]|\.\w)",
        re.I,
    )


def owner_relation(text, ctx):
    """Phrases that relay the owner's own preferences, corrections or relations."""
    bare = _QUOTED.sub(" ", text)
    return [
        ("owner-relation", m.group(0)) for p in OWNER_RELATION for m in p.finditer(bare)
    ]


def private_doc_ref(text, ctx):
    """References to a private artefact: "see the owner digest", "in the private notes"."""
    bare = _QUOTED.sub(" ", text)
    found = []
    for p in PRIVATE_DOC:
        for m in p.finditer(bare):
            hit = ("private-doc-ref", m.group(0))
            if hit not in found:
                found.append(hit)
    return found


@lru_cache(maxsize=256)
def _compiled(pattern):
    return re.compile(pattern)


def private_repo_names(private_slugs, public_slugs=(), *, target="", public_names=()):
    """Bare names of private repos distinctive enough to flag without their owner.

    A name counts (a leading ``_`` stripped) when it is at least :data:`MIN_BARE_NAME_LEN`
    long; is not made of words (each ``_``/``-`` part a dictionary or stop word, possibly
    inflected, or two letters or fewer: ``media_player``, ``hailing``); is not also the
    name of a known public repo, of the target, or in ``public_names`` (a product or
    package name that is public although its repo is not); and is not part of the
    target's owner (an organisation named after its product). With no dictionary on the
    machine nothing can be told apart from a word, so no name counts (see the tests).
    """
    if not dictionary_words():
        return set()

    def bare(slug):
        return slug.lower().rpartition("/")[2]

    target_owner = target.lower().partition("/")[0] if target else ""
    taken = {bare(s) for s in public_slugs} | {n.lower() for n in public_names}
    if target:
        taken.add(bare(target))
    out = set()
    for slug in private_slugs:
        name = bare(slug).lstrip("_")
        if (
            len(name) >= MIN_BARE_NAME_LEN
            and name not in taken
            and not (target_owner and name in target_owner)
            and not _made_of_words(name)
        ):
            out.add(name)
    return out


def _made_of_words(name: str) -> bool:
    """Every ``_``/``-`` part of ``name`` is a word, an inflected word, or two letters or fewer."""
    return all(len(part) <= 2 or _is_word(part) for part in re.split(r"[_-]+", name))


def _is_word(word: str) -> bool:
    """``word`` is a common word, or one with a common ending (``hailing``, ``crews``)."""
    if is_common(word):
        return True
    for ending in ("ing", "ed", "es", "s"):
        stem = word[: -len(ending)]
        if (
            word.endswith(ending)
            and len(stem) >= MIN_TERM_LEN
            and (is_common(stem) or is_common(stem + "e"))
        ):
            return True
    return False


@lru_cache(maxsize=64)
def _bare_names_pattern(names: tuple):
    alternation = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![\w./-])(?:{alternation})(?![\w-])", re.I)


#: What may follow a repository slug for it to be that slug: not a name character, nor a
#: dot that goes on into a longer name; a sentence's final dot and ``.git`` end it, and
#: so does the ``_`` that ends an emphasis.
_SLUG_END = r"_*(?![\w-]|\.(?!git_*\b|_+(?!\w))[\w-])"


def _house_owners(ctx) -> frozenset:
    """The house owners (ASCII-lowercased) of a house post, else none.

    Only ``ctx["house_owners"]``, which the caller that decided "house" passed with the
    check: the owners that excuse a reference are the ones that made the target a house.
    """
    if ctx.get("audience") != "house":
        return frozenset()
    owners = ctx.get("house_owners") or ()
    return frozenset(ascii_lower(str(o)) for o in owners)


def private_ref(text, ctx):
    """Private repos, companions, the operator's private patterns and this machine's paths.

    In a house post (``ctx["audience"] == "house"``) only what is not the house's own:
    another owner's private repository, and companions when ``private_owner`` is not a
    house owner.

    >>> ctx = {"audience": "house", "private_owner": "octo", "private_patterns": [r"\bwork/x"],
    ...        "private_slugs": ["acme/ledger", "clientco/merger"],
    ...        "house_owners": ["acme", "octo"]}
    >>> private_ref("acme/ledger, octo/_notes, work/x and clientco/merger", ctx)
    [('private-ref', 'clientco/merger')]
    """
    house = ctx.get("audience") == "house"
    owners = _house_owners(ctx)
    patterns = [] if house else [_compiled(p) for p in ctx.get("private_patterns", ())]
    own = ctx.get("private_owner")
    if own and ascii_lower(str(own)) not in owners:
        # after a "_" too: it may start an emphasis
        patterns.append(_compiled(rf"(?i)(?<![^\W_]){re.escape(own)}/_[\w.-]+"))
    if not house and ctx.get("surface") != "unparsed command":
        patterns += _local_paths()
    out = [("private-ref", m.group(0)) for p in patterns for m in p.finditer(text)]
    target = (ctx.get("repo") or "").lower()
    folded = _folded(text)
    # what this text was looked up for counts by its full name only (not its bare name)
    for slug in (*ctx.get("private_slugs", ()), *ctx.get("named_private", ())):
        if _folded(slug) not in folded:  # the pattern of every slug is slow
            continue
        if ascii_lower(slug.split("/")[0]) in owners:
            continue  # the house's own private work
        if slug.lower() != target and re.search(
            rf"(?<![\w.-])_*{re.escape(slug)}{_SLUG_END}", text, re.I
        ):
            out.append(("private-ref", slug))
    if (
        ctx.get("audience", "public") == "public" and target
    ):  # a shared audience may know them
        names = private_repo_names(
            [s.lower() for s in ctx.get("private_slugs", ())],
            ctx.get("public_slugs", ()),
            target=target,
            public_names=(ctx.get("settings") or {}).get("public_names") or (),
        )
        if names:
            found = _bare_names_pattern(tuple(sorted(names))).findall(text)
            out += [("private-ref", name) for name in sorted({f.lower() for f in found})]
    return out


def person_profile(text, ctx):
    """A passage or a record that describes a person: several kinds of detail close together.

    The term names the kinds, never the words found: they are the personal data. It reads
    English only, and a person called "they" is not seen.

    >>> person_profile("Her name is Ada. She is 9 years old, was born in Ulm with her "
    ...     "brother, and she loves chess.", {})
    [('person-profile', 'a description of a person (age, name, place, relative, taste)')]
    >>> person_profile("Her brother is 9 years old.", {})
    []
    """
    hits, absent = [], 0
    for kind, pattern in PROFILE_SIGNALS.items():
        found = [
            (m.start(), kind, "key" in m.re.groupindex and m.group("key") is not None)
            for m in pattern.finditer(text)
        ]
        absent += not found
        if absent > len(PROFILE_SIGNALS) - PROFILE_KINDS:  # too few kinds are left
            return []
        hits += found
    hits.sort()
    best: set = set()
    first = 0
    for last, (at, _, _) in enumerate(hits):
        while at - hits[first][0] > PROFILE_WINDOW:
            first += 1
        near = hits[first : last + 1]
        kinds = {kind for _, kind, _ in near}
        said = {kind for _, kind, is_field in near if not is_field}
        enough = len(kinds) >= PROFILE_KINDS_WEAK or (
            "age" in said and len(said) >= PROFILE_KINDS
        )
        if enough and len(kinds) > len(best):
            best = kinds
    if not best:
        return []
    return [("person-profile", f"a description of a person ({', '.join(sorted(best))})")]


def session_link(text, ctx):
    """Claude session links (not on commits, whose session links a commit hook strips)."""
    if ctx.get("surface") == "git commit":
        return []
    return [("session-link", m.group(0)) for m in SESSION_LINK.finditer(text)]


def credential(text, ctx):
    """Credential-shaped strings, named by pattern; the secret itself is never returned."""
    from openloops.egress import find_credentials  # lazy: the CLI starts without it

    return [("credential", name) for name, _ in find_credentials(text)]


#: The arguments of a gitleaks-compatible scanner's ``stdin`` command (betterleaks 1.x and
#: gitleaks 8 share them): a JSON report on stdout, the secret redacted, exit 0 on a find.
#: Never a validation flag: checking whether a credential is live sends it to its vendor.
SCANNER_ARGS = (
    "stdin",
    "--report-format",
    "json",
    "--report-path",
    "-",
    "--no-banner",
    "--redact",
    "--exit-code",
    "0",
)
#: Environment variables that would switch a scanner's live validation on; never passed.
SCANNER_ENV_DROPPED = ("BETTERLEAKS_VALIDATE", "BETTERLEAKS_ANALYZE")
#: Seconds the scanner may take, within what is left of the check's budget.
SCANNER_TIMEOUT = 5.0


class ScannerUnavailable(RuntimeError):
    """A configured scanner did not run; an unattended check must not pass without it."""


def scanner_credential(text, ctx):
    """What an external secret scanner finds, named ``<scanner>:<rule id>``.

    Off unless the operator sets ``credential_scanner`` (``betterleaks`` is the one
    weighed in thorwhalen/pubcheck#3; any gitleaks-compatible ``stdin`` command works,
    with ``credential_scanner_args`` for another argument list). It adds the long tail of
    vendor formats to the built-in :func:`credential`, which stays.

    It runs once per check, over every text of the post together (``whole_batch``), by line
    and on one line without the lines an allow comment excuses. The text goes on
    stdin, never in argv; the report is redacted; validation is never asked for; the
    scanner runs from a neutral folder, so a repo's own scanner config is not read, and
    only from an absolute path outside the current folder.

    A scanner that is missing, fails or runs out of time is a gap, logged every time. An
    attended check carries on with the built-in patterns (and says so once on stderr);
    an **unattended** one raises :class:`ScannerUnavailable`, so the check is
    ``unavailable`` and the text is held, as any other lookup that cannot be made.

    >>> scanner_credential("AKIA...", {})  # no scanner configured
    []
    """
    conf = ctx.get("settings") or {}
    scanner = conf.get("credential_scanner")
    if not scanner:
        return []
    try:
        report = _run_scanner(scanner, conf, text, ctx)
    except ScannerUnavailable as gap:
        log_event(writer="pubcheck", event="credential_scanner_gap", reason=str(gap))
        if ctx.get("unattended"):
            raise
        _say_once(str(gap))
        return []
    name = Path(scanner).name
    return [
        ("credential", f"{name}:{f.get('RuleID') or 'unknown'}")
        for f in report
        if isinstance(f, Mapping)
    ]


scanner_credential.whole_batch = True


def _run_scanner(scanner, conf, text, ctx) -> list:
    """The scanner's findings for ``text``; raises :class:`ScannerUnavailable` on any gap."""
    if not isinstance(scanner, str):
        raise ScannerUnavailable("credential_scanner must be a command name or path")
    args = conf.get("credential_scanner_args") or SCANNER_ARGS
    if isinstance(args, str):
        args = shlex.split(args)
    if not all(isinstance(a, str) for a in args):
        raise ScannerUnavailable("credential_scanner_args must be a list of strings")
    exe = shutil.which(scanner)
    if exe is None:
        raise ScannerUnavailable(f"credential_scanner {scanner!r} not found")
    exe = os.path.realpath(exe)
    here = os.path.realpath(os.getcwd())
    if exe.startswith(here + os.sep):
        raise ScannerUnavailable(
            f"credential_scanner {scanner!r} resolves inside the current folder; refused"
        )
    env = {k: v for k, v in os.environ.items() if k not in SCANNER_ENV_DROPPED}
    budget = ctx.get("budget") or Budget(None)
    done = budget.run(
        [exe, *args], cap=SCANNER_TIMEOUT, stdin=text, env=env, cwd=tempfile.gettempdir()
    )
    if done is None:
        raise ScannerUnavailable(
            f"credential_scanner {scanner!r} failed or ran out of time"
        )
    if done.returncode != 0:
        raise ScannerUnavailable(
            f"credential_scanner {scanner!r} exited {done.returncode}"
        )
    try:
        report = json.loads(done.stdout)
    except ValueError:
        raise ScannerUnavailable(
            f"credential_scanner {scanner!r} printed no JSON report"
        ) from None
    if report is None:  # Go encodes an empty slice as null
        return []
    if not isinstance(report, list):
        raise ScannerUnavailable(f"credential_scanner {scanner!r} printed no list")
    return report


def is_scanner_finding(finding) -> bool:
    """True for a credential an external scanner found (its term is ``<scanner>:<rule>``).

    The built-in patterns name their findings without a colon, and only they are known
    to :func:`pubcheck.hold.redact`.

    >>> is_scanner_finding(("credential", "betterleaks:slack-webhook-url"))
    True
    >>> is_scanner_finding(("credential", "github_token"))
    False
    """
    category, term = finding
    return category == "credential" and ":" in term


@lru_cache(maxsize=None)
def _say_once(why: str) -> None:
    """Say once per process, on stderr, that an attended check ran without the scanner."""
    print(f"pubcheck: {why}; built-in credential patterns only", file=sys.stderr)


def mention(text, ctx):
    """``@login`` and ``@org/team`` outside code spans and blocks: each notifies someone."""
    bare = _CODE.sub(" ", text)
    return [("mention", "@" + m.group(1)) for m in MENTION.finditer(bare)]


#: The detectors for an attended writer (a Claude Code session): the seam is this tuple.
DETECTORS: tuple[Detector, ...] = (
    registry,
    owner_relation,
    private_ref,
    private_doc_ref,
    person_profile,
    session_link,
    credential,
    scanner_credential,
)
#: An unattended writer also holds every @mention: nobody chose to notify that person.
UNATTENDED_DETECTORS: tuple[Detector, ...] = DETECTORS + (mention,)
#: For a shared target (private, read by others than the operator): what such readers may
#: not see. Their relations to the operator are theirs to read, and so are their own names,
#: which ``ctx["terms"]`` leaves out (:func:`pubcheck.sources.audience_vocabulary`).
SHARED_DETECTORS: tuple[Detector, ...] = (
    registry,
    private_ref,
    private_doc_ref,
    session_link,
    credential,
    scanner_credential,
)
SHARED_UNATTENDED_DETECTORS: tuple[Detector, ...] = SHARED_DETECTORS + (mention,)
#: For a house target (private, read only by members of the operator's own organisations):
#: they may see references to the operator's own private work, not another owner's private
#: repository (``private_ref`` is house-aware) nor a credential.
HOUSE_DETECTORS: tuple[Detector, ...] = (private_ref, credential, scanner_credential)
HOUSE_UNATTENDED_DETECTORS: tuple[Detector, ...] = HOUSE_DETECTORS + (mention,)


def _on_one_line(text: str) -> str:
    """``text`` on one line, without the lines that an allow comment excuses."""
    lines = (line for line in text.split("\n") if not _ALLOW.search(line))
    return re.sub(r"\s+", " ", "\n".join(lines))


def findings(texts: Iterable[str], ctx: Mapping, *, detectors=DETECTORS) -> list[Finding]:
    """``[(category, term)]``, each once, found by ``detectors`` in any of ``texts``."""
    seen: list[Finding] = []
    texts = [re.sub(r"\r\n?", "\n", text or "") for text in texts]
    # a sentence wrapped in a comment is one sentence
    bare = [_COMMENT.sub("\n", text) for text in texts]
    flat = [re.sub(r"\s+", " ", text) for text in bare]
    # a detector that starts a process sees the whole post once, in two forms: by line, as an
    # allow comment is about its line, and each text on one line, as a value may be lines away
    # from its name (a scanner bounds the lines and the blanks between them)
    whole = ["\n".join(re.sub(r"[^\S\n]+", " ", text) for text in bare)]
    if any("\n" in text.strip() for text in bare):
        whole[0] += _APART + "\n".join(map(_on_one_line, bare))
    for detect in detectors:
        for text in whole if getattr(detect, "whole_batch", False) else flat:
            for hit in detect(text, ctx):
                if hit not in seen:
                    seen.append(hit)
    return seen
