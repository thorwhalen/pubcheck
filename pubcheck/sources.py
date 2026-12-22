"""What the check looks up: a repo's visibility, the acquaint registry, private companions.

**Visibility** comes from a visibility cache shared with other tools on the machine
(``~/.cache/priv/repo_visibility/<sanitized remote>.json``, ``$PRIV_VISIBILITY_CACHE_DIR``,
24 h; one JSON file per remote: ``remote``, ``slug``, ``is_private``, ``checked_at``). Every
fresh entry is read, whatever its remote spelling. A miss asks ``gh repo view`` and records
the answer in the same format. Unknown (offline, no ``gh``, no such repo) is ``None``,
which the check treats as public. An unattended check also asks about the repositories
its text names and the cache does not know (:func:`look_up_named`), so that one nobody
worked in on this machine is not published by its name.

**Readership** (:func:`repo_readership`) is one fresh GraphQL call, never cached: a
repository's visibility, whether an organisation owns it, and how many outside
collaborators it has. correspond's ``before_send`` asks it before treating a target as a
house target; any doubt is ``None``, and the target is then checked as shared.

**The registry** is acquaint's Do-not-identify vocabulary for a public audience
(``acquaint disclosure --audience '{"scope": "public"}' --json``), cached an hour in
``~/.cache/public-text-guard/`` (``term`` and ``entity`` only, mode 0600). A stale cache
serves when acquaint cannot be asked. ``$PUBLIC_TEXT_GUARD_VOCAB_FILE`` names a JSON list
to use instead, whatever the audience (tests).

For a shared target the same question is asked about its own readers
(:func:`audience_vocabulary`), fresh each time.

>>> parse_slug("git@github.com:octo/app.git")
'octo/app'
>>> terms_for([{"term": "Ada Quill", "entity": "person:a"}, {"term": "AQ", "entity": "person:a"}], "o/r")
['Ada Quill']
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import shutil
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

from pubcheck.base import Budget, cache_dir, write_private
from pubcheck.detectors import MIN_TERM_LEN, is_common, names_term
from pubcheck.named import named_slugs

VISIBILITY_CACHE_ENV = "PRIV_VISIBILITY_CACHE_DIR"  # the shared cache's own name
VISIBILITY_TTL = 24 * 60 * 60
VOCAB_FILE_ENV = "PUBLIC_TEXT_GUARD_VOCAB_FILE"
VOCAB_TTL = 60 * 60
VOCAB_MAX_AGE = (
    7 * 24 * 60 * 60
)  # an old copy serves when acquaint cannot answer, up to this age
COMPANION_TTL = 24 * 60 * 60
#: The most lookups one check makes for the repositories its text names, and their seconds.
NAMED_LOOKUPS = 5
#: How many times its limit a lookup may ask in all, when what it finds is public.
NAMED_ROUNDS = 4
NAMED_SECONDS = 4.0
NAMED_MISSING_TTL = 60 * 60
ACQUAINT_CANDIDATES = ("~/.pyenv/shims/acquaint", "~/.local/bin/acquaint")
PUBLIC_AUDIENCE = '{"scope": "public"}'

# ---- visibility ----


def parse_slug(remote_url):
    """``owner/repo`` from a github.com remote URL, else ``None``."""
    url = (remote_url or "").strip()
    m = re.match(r"^[\w.+-]+@([^:/]+):(.+)$", url) or re.match(
        r"^[a-zA-Z][a-zA-Z0-9+.-]*://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)$", url
    )
    if not m or m.group(1).lower() != "github.com":
        return None
    path = m.group(2).strip("/")
    path = path[:-4] if path.endswith(".git") else path
    return path if path.count("/") == 1 else None


def _visibility_dir():
    return Path(
        os.environ.get(VISIBILITY_CACHE_ENV) or "~/.cache/priv/repo_visibility"
    ).expanduser()


def cache_key(remote_url):
    """The cache's file name for a remote."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", remote_url)


def _read_json(file: Path):
    """What ``file`` holds; ``None`` when it cannot be read."""
    try:
        return json.loads(file.read_text())
    except (OSError, ValueError, RecursionError):  # the last: nested too deep
        return None


def _is_recent(when, *, ttl: float, now: float) -> bool:
    """Whether ``when``, read from a file that may be damaged, is a time of the last
    ``ttl`` seconds.

    >>> [_is_recent(w, ttl=60, now=100) for w in (50, 40, 101, 10**400, True, "50", None)]
    [True, False, False, False, False, False, False]
    """
    # compared, not subtracted: a huge integer does not fit a float
    return type(when) in (int, float) and now - ttl < when <= now


def cached_visibility(*, now=None, directory=None):
    """``{slug (lowercase): is_private}`` from every fresh entry of the shared visibility
    cache; a damaged file is passed over."""
    now = time.time() if now is None else now
    d = directory or _visibility_dir()
    out = {}
    try:
        files = list(d.glob("*.json"))
    except OSError:
        return out
    for f in files:
        data = _read_json(f)
        if not isinstance(data, dict):
            continue
        slug, remote = data.get("slug"), data.get("remote")
        if not slug and isinstance(remote, str):
            slug = parse_slug(remote)
        private = data.get("is_private")
        if slug and isinstance(slug, str) and isinstance(private, bool):
            if _is_recent(data.get("checked_at"), ttl=VISIBILITY_TTL, now=now):
                out[slug.lower()] = private
    return out


def _view(slug, *, budget: Budget):
    """``(answer, name)``: :func:`gh_repo_view`'s answer, and the name of the repository it
    is about, which is not ``slug`` when GitHub followed a rename or a transfer."""
    if not shutil.which("gh"):
        return None, slug
    fields = ["--json", "isPrivate,nameWithOwner"]
    fields += ["-q", '"\\(.isPrivate) \\(.nameWithOwner)"']
    r = budget.run(["gh", "repo", "view", slug, *fields])
    if r is None:
        return None, slug
    if r.returncode == 0:
        private, _, name = r.stdout.strip().partition(" ")
        return {"true": True, "false": False}.get(private), name or slug
    missing = "Could not resolve to a Repository" in r.stderr
    return "missing" if missing else None, slug


def gh_repo_view(slug, *, budget: Budget):
    """``True`` private, ``False`` public, ``"missing"`` no such repo, ``None`` unknown."""
    return _view(slug, budget=budget)[0]


#: One GraphQL query for what makes a house target: the name GitHub answers for (a
#: transferred or renamed repository is followed to its new name), visibility,
#: organisation, outsiders.
READERSHIP_QUERY = (
    "query($o:String!,$n:String!){repository(owner:$o,name:$n){nameWithOwner "
    "visibility isInOrganization collaborators(affiliation:OUTSIDE){totalCount}}}"
)
#: Tries of the readership lookup (a second only when the first returned no JSON).
READERSHIP_TRIES = 2
#: Seconds between two tries of the readership lookup.
READERSHIP_PAUSE = 0.25
#: The longest pause between two tries, whatever a caller asks: a write is waiting.
MAX_READERSHIP_PAUSE = 0.5


def _readership(data) -> dict | None:
    """The facts of a parsed ``READERSHIP_QUERY`` answer, or ``None`` when one is missing.

    >>> repo = {"nameWithOwner": "acme/vault", "visibility": "PRIVATE",
    ...     "isInOrganization": True, "collaborators": {"totalCount": 0}}
    >>> _readership({"data": {"repository": repo}})  # doctest: +NORMALIZE_WHITESPACE
    {'name_with_owner': 'acme/vault', 'visibility': 'PRIVATE', 'in_organization': True,
     'outside_collaborators': 0}
    >>> _readership({"data": {"repository": {**repo, "collaborators": None}}}) is None
    True
    """
    inner = data.get("data") if isinstance(data, dict) else None
    repo = inner.get("repository") if isinstance(inner, dict) else None
    if not isinstance(repo, dict):
        return None
    people = repo.get("collaborators")
    count = people.get("totalCount") if isinstance(people, dict) else None
    visibility, in_org = repo.get("visibility"), repo.get("isInOrganization")
    name = repo.get("nameWithOwner")
    if not (
        isinstance(count, int)
        and not isinstance(count, bool)
        and isinstance(visibility, str)
        and isinstance(in_org, bool)
        and isinstance(name, str)
    ):
        return None
    return {
        "name_with_owner": name,
        "visibility": visibility,
        "in_organization": in_org,
        "outside_collaborators": count,
    }


def repo_readership(
    slug,
    *,
    budget: Budget,
    tries: int = READERSHIP_TRIES,
    pause: float = READERSHIP_PAUSE,
) -> dict | None:
    """Who may read ``slug``, fresh from GitHub:
    ``{name_with_owner, visibility, in_organization, outside_collaborators}``.

    ``name_with_owner`` is the repository GitHub answered for, which differs from ``slug``
    when it followed a transfer or a rename. ``None`` when it cannot be known: no ``gh``, a
    call out of time, an answer with ``errors`` (``collaborators`` is null and FORBIDDEN
    when the account may not count them), a failed exit, or a missing fact. Only a call
    that returned no JSON at all (a transport failure) is tried again, up to ``tries`` in
    all, ``pause`` seconds apart (at most ``MAX_READERSHIP_PAUSE``): every other answer
    would be the same again.
    """
    if not shutil.which("gh") or str(slug).count("/") != 1:
        return None
    owner, name = str(slug).split("/")
    argv = ["gh", "api", "graphql", "-f", f"query={READERSHIP_QUERY}"]
    argv += ["-f", f"o={owner}", "-f", f"n={name}"]
    for attempt in range(max(1, tries)):
        if attempt:
            wait = min(pause, MAX_READERSHIP_PAUSE)
            if budget.left() <= wait:
                break
            time.sleep(wait)
        r = budget.run(argv)
        if r is None:
            return None  # out of time: a second try would be too
        try:
            data = json.loads(r.stdout)
        except ValueError:
            continue  # no answer from GitHub: worth one more try
        if r.returncode != 0 or not isinstance(data, dict) or data.get("errors"):
            return None  # GitHub's own answer: asking again would not change it
        return _readership(data)
    return None


def write_visibility(slug, is_private, remote=None):
    """Record a verdict in the shared cache's format."""
    remote = remote or f"https://github.com/{slug}"
    d = _visibility_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{cache_key(remote)}.json.tmp"
        tmp.write_text(
            json.dumps(
                {
                    "remote": remote,
                    "slug": slug,
                    "is_private": is_private,
                    "checked_at": time.time(),
                }
            )
        )
        tmp.replace(d / f"{cache_key(remote)}.json")
    except OSError:
        pass


def lookup_visibility(slug, cache, *, budget: Budget, remote=None):
    """``True`` private, ``False`` public, ``None`` unknown (does not exist, or offline)."""
    if slug.lower() in cache:
        return cache[slug.lower()]
    private = gh_repo_view(slug, budget=budget)
    if isinstance(private, bool):
        cache[slug.lower()] = private
        write_visibility(slug, private, remote)
        return private
    return None


def _existence() -> dict:
    """``{slug (lowercase): {exists, private, checked_at}}``: the answers of the last day."""
    known, now = _read_json(cache_dir() / "companions.json"), time.time()
    if not isinstance(known, dict):
        return {}

    def recent(hit):
        when = hit.get("checked_at") if isinstance(hit, dict) else None
        return _is_recent(when, ttl=COMPANION_TTL, now=now)

    return {slug: hit for slug, hit in known.items() if recent(hit)}


def _remember(answers: Mapping) -> None:
    """Record :func:`gh_repo_view` answers by slug; ``None`` is no answer."""
    known, now = _existence(), time.time()
    for slug, answer in answers.items():
        if answer is not None:
            known[slug.lower()] = {
                "exists": answer != "missing",
                "private": answer if isinstance(answer, bool) else None,
                "checked_at": now,
            }
    write_private(cache_dir() / "companions.json", json.dumps(known))


def companion_exists(slug, cache, *, budget: Budget):
    """Whether ``slug`` exists (remembered a day); ``None`` when it cannot be asked."""
    if slug.lower() in cache:
        return True
    hit = _existence().get(slug.lower())
    if hit is not None:
        return hit.get("exists")
    answer = gh_repo_view(slug, budget=budget)
    if answer is None:
        return None
    if isinstance(answer, bool):
        cache[slug.lower()] = answer
        write_visibility(slug, answer)
    _remember({slug: answer})
    return answer != "missing"


# ---- the repositories a text names ----


def look_up_named(
    texts: Iterable[str],
    cache,
    *,
    budget: Budget,
    owners: Iterable[str] = (),
    skip_owners: Iterable[str] = (),
    target: str | None = None,
    limit: int = NAMED_LOOKUPS,
    seconds: float = NAMED_SECONDS,
    reserve: float = 0.0,
) -> tuple[list[str], int]:
    """``(private, unanswered)``: the private repositories ``texts`` name that ``cache``
    does not know, and how many could not be asked about.

    At most ``limit`` are looked up (:func:`~pubcheck.named.named_slugs`' first), not
    counting those that prove public (a list of requirements would take every place), nor
    more than :data:`NAMED_ROUNDS` times that in all; :data:`NAMED_LOOKUPS` at a time, within
    ``seconds`` and leaving ``reserve`` seconds of
    ``budget`` for what comes after. Neither ``target`` nor those of ``skip_owners`` are
    asked about, and a text with a credential in it (held for that) is not read at all. A
    former name of ``target``, which GitHub answers for with the target, is not private.

    The answers are for the caller: neither ``cache`` nor the visibility cache on disk
    learns them, or a text could change what other checks do (a private one would excuse a
    later post *to* it from being scanned, a public one would free the bare name of the
    operator's own private repository). They are remembered apart: a public one for a day, one
    GitHub does not show this account for an hour (another account may see it). A private one is
    asked about again each time, since it may have been opened; what is remembered serves
    when there is no answer.
    """
    from openloops.egress import find_credentials  # lazy: the CLI starts without it

    known, now = _existence(), time.time()
    skipped = {o.lower() for o in skip_owners}
    owners = {*owners, *(slug.partition("/")[0] for slug in cache)}

    def settled(slug):
        hit = known.get(slug, {})
        missing = hit.get("exists") is False
        return hit.get("private") is False or (
            missing and now - hit["checked_at"] < NAMED_MISSING_TTL
        )

    named = [
        slug
        for slug in named_slugs(
            (t for t in texts if not find_credentials(t)), owners=owners
        )
        if slug.lower() not in cache
        and slug.lower() != (target or "").lower()
        and slug.partition("/")[0].lower() not in skipped
        and not settled(slug.lower())
    ]
    if not named:
        return [], 0
    share = Budget(min(seconds, budget.left(float("inf")) - reserve))
    found: dict[str, tuple] = {}
    places, waiting = limit, named[: limit * NAMED_ROUNDS]
    with ThreadPoolExecutor(min(len(waiting), NAMED_LOOKUPS)) as pool:
        while places > 0 and waiting:  # out of time, each is unanswered at once
            asked, waiting = waiting[:places], waiting[places:]
            answers = pool.map(lambda slug: _view(slug, budget=share), asked)
            found.update(zip(asked, answers))
            places -= sum(found[slug][0] is not False for slug in asked)
    budget.lookups += share.lookups
    own = {s for s, (_, name) in found.items() if name.lower() == (target or "").lower()}
    named = [slug for slug in named if slug not in own]
    answers = {slug: answer for slug, (answer, _) in found.items() if slug not in own}
    _remember(answers)
    private = [
        slug
        for slug in named
        if answers.get(slug) is True
        or (answers.get(slug) is None and known.get(slug.lower(), {}).get("private"))
    ]
    return private, list(answers.values()).count(None)


def origin(directory, *, budget: Budget):
    """``(slug, remote url)`` of ``directory``'s ``origin``, or ``(None, None)``."""
    if not directory:
        return None, None
    r = budget.run(["git", "-C", str(directory), "remote", "get-url", "origin"], cap=5)
    if r is None or r.returncode != 0:
        return None, None
    url = r.stdout.strip()
    return parse_slug(url), url


# ---- the acquaint registry ----


def _acquaint():
    found = shutil.which("acquaint")
    if found:
        return found
    for c in ACQUAINT_CANDIDATES:
        p = Path(c).expanduser()
        if p.exists():
            return str(p)
    return None


def _disclosure(audience: str, budget: Budget) -> tuple[dict | None, bool]:
    """``(answer, whole)``: acquaint's disclosure answer for ``audience`` (JSON), ``None``
    when it has none (not installed, out of time, a failure, an answer without a vocabulary,
    or with a row that does not say which term of which record it withholds). It is not
    ``whole`` when acquaint could not read a record, whose names are then a best effort."""
    exe = _acquaint()
    if not exe:
        return None, False
    r = budget.run([exe, "disclosure", "--audience", audience, "--json"])
    if r is None or r.returncode != 0:
        return None, False
    try:
        answer = json.loads(r.stdout)
    except ValueError:
        return None, False
    if not isinstance(answer, dict) or not isinstance(answer.get("vocabulary"), list):
        return None, False
    for row in answer["vocabulary"]:
        if not isinstance(row, dict):
            return None, False
        if not all(isinstance(row.get(k), str) for k in ("term", "entity")):
            return None, False
    gaps = answer.get("gaps")
    return answer, isinstance(gaps, dict) and not gaps.get("unreadable")


def _record_of(address: str, budget: Budget) -> str | None:
    """The one person or organisation acquaint says owns ``address`` (``github:octocat``),
    as its vocabulary names it (``person:ada``); ``None`` when there is none, several, or
    no answer."""
    exe = _acquaint()
    r = budget.run([exe, "resolve", address, "--json"]) if exe else None
    if r is None or r.returncode != 0:
        return None
    try:
        answer = json.loads(r.stdout)
        owners = {m["key"] for m in answer["matches"]} if answer["ok"] is True else set()
    except (ValueError, KeyError, TypeError):
        return None
    folder, _, slug = str(owners.pop()).partition("/") if len(owners) == 1 else ("",) * 3
    kind = {"people": "person", "orgs": "org"}.get(folder)
    return f"{kind}:{slug}" if kind and slug else None


def _is_unsealed(organisation: str, budget: Budget) -> bool:
    """Whether acquaint reads the whole record of ``organisation`` (``org:acme``) and finds
    no seal in it. Asked for by itself: a disclosure answer lists the people a seal
    reaches, so one given to an organisation nobody is linked to reads there as none."""
    exe = _acquaint()
    argv = [exe, "who", organisation, "-f", "sealed_from", "--json"]
    r = budget.run(argv) if exe else None
    try:
        answer = json.loads(r.stdout) if r is not None else None
    except ValueError:
        return False
    return (
        isinstance(answer, dict)
        and answer.get("key") == f"orgs/{organisation.partition(':')[2]}"
        and answer.get("field") == "sealed_from"
        and not answer.get("warnings")
        and answer.get("value") in (None, [])
    )


def _rows(answer: Mapping) -> list[dict]:
    """The ``{term, entity}`` rows of a disclosure answer's vocabulary."""
    return [{"term": v["term"], "entity": v["entity"]} for v in answer["vocabulary"]]


def _fetch_vocabulary(budget: Budget) -> tuple[list[dict] | None, bool]:
    answer, whole = _disclosure(PUBLIC_AUDIENCE, budget)
    return (None if answer is None else _rows(answer)), whole


def _vocabulary_file() -> tuple[list, bool] | None:
    """``(rows, available)`` from ``$PUBLIC_TEXT_GUARD_VOCAB_FILE``, or ``None`` when it is unset."""
    override = os.environ.get(VOCAB_FILE_ENV)
    if not override:
        return None
    try:
        rows = json.loads(Path(override).read_text())
    except (OSError, ValueError):
        return [], False
    return rows, bool(rows)


def own_logins(audience: Mapping | None) -> list[str]:
    """The operator's GitHub logins among the readers of ``audience``."""
    readers = (audience or {}).get("readers") or ()
    return [
        str(r["handle"])
        for r in readers
        if isinstance(r, Mapping)
        and r.get("is_self") is True
        and r.get("channel") == "github"
        and r.get("handle")
    ]


def own_repositories(audience: Mapping | None, cache: Mapping, target: str | None):
    """The repositories of the operator (:func:`own_logins`) that are known to exist: the
    ``target``, those of the visibility ``cache``, and the public ones looked up lately."""
    logins = {login.lower() for login in own_logins(audience)}
    if not logins:
        return []
    known = {(target or "").lower(), *cache}
    known |= {slug for slug, hit in _existence().items() if hit.get("private") is False}
    return sorted(slug for slug in known if slug.partition("/")[0] in logins)


def _bare(term: str) -> str:
    """A term as an address is compared: ``@Octo`` is ``octo``."""
    return term.lower().lstrip("@")


def audience_vocabulary(
    audience: Mapping | None,
    *,
    budget: Budget,
    named: Callable[[str], bool] = lambda term: True,
):
    """``(rows, available)``: the names that at least one of ``audience``'s readers may not see.

    ``audience`` is the record :func:`pubcheck.correspond.disclosure_audience` makes of a
    correspond ``Audience``, which acquaint judges: each listed reader by their own
    clearance, the readers it cannot list as strangers or at their organisation's recorded
    clearance. Any other mapping (one that does not say ``readers_know_each_other``, such
    as an ``Audience`` as correspond writes it) has not been checked for readers nobody
    could list, so it is judged as read by strangers too. ``None`` means the readers are
    unknown: every name a public reader may not see is withheld (:func:`vocabulary`).

    With ``audience["readers_know_each_other"]`` true, the listed readers' own names are
    left out (they are who the post is written to), except for a record sealed from a
    person acquaint can name, a reader or not: the seal may hold for a reader it could not
    match to that person. Without it a reader's name is withheld from the others. It is the
    operator's post, so the handle of a reader marked ``is_self`` is always left out as a
    person's name, and so is the record acquaint says that address belongs to (never one
    that only shares the handle). acquaint is asked whose address it is only when
    ``named(term)`` says that the text has another term of a record with that handle.

    An answer about an audience is asked fresh and never cached: tiers and seals change, and
    a copy made for other readers, even the public one, may lack a name sealed from one of
    these. So when acquaint cannot answer, knows no record at all, or could not read one of
    them, ``available`` is False; in the last case the rows it did give are still returned.
    """
    if audience is None:
        return vocabulary(budget=budget)
    readers = audience.get("readers")
    readers = [r for r in readers if isinstance(r, Mapping)] if readers else []
    if not isinstance(audience.get("readers_know_each_other"), bool) or audience.get(
        "defaulted"
    ):
        audience = {**audience, "scope": "public", "readers_know_each_other": False}
    if not readers:  # a list with nobody in it is not a complete one
        audience = {
            **audience,
            "readers": audience.get("readers") or [],
            "complete": False,
        }
    from_file = _vocabulary_file()
    if from_file is not None:
        return from_file
    answer, whole = _disclosure(json.dumps(dict(audience)), budget)
    if answer is None or not answer.get("entities"):
        return [], False
    entities, people, gaps = (answer.get(k) for k in ("entities", "people", "gaps"))
    if not all(isinstance(part, dict) for part in (entities, people, gaps)):
        return [], False
    rows = answer["vocabulary"]
    own: dict[str, list[str]] = {}  # the operator's handles, and the addresses with each
    for r in readers:
        if r.get("is_self") is True and r.get("handle"):
            address = f"{r.get('channel')}:{r['handle']}"
            own.setdefault(_bare(str(r["handle"])), []).append(address)

    def is_own_handle(row) -> bool:
        return row["entity"].startswith("person:") and _bare(row["term"]) in own

    rows_of: dict[str, list[dict]] = {}
    for v in rows:
        rows_of.setdefault(v["entity"], []).append(v)
    operator = set()
    for entity, terms in rows_of.items():
        handles = {_bare(v["term"]) for v in terms if is_own_handle(v)}
        if handles and any(named(v["term"]) for v in terms if not is_own_handle(v)):
            addresses = [a for handle in sorted(handles) for a in own[handle]]
            if any(_record_of(a, budget) == entity for a in addresses):
                operator.add(entity)
    present = set()
    if audience["readers_know_each_other"] is True:
        present = {f"person:{slug}" for slug in people}
        present -= {ref for ref, e in entities.items() if (e or {}).get("sealed_from")}
        # "person:ada: <the seal that names nobody>"
        present -= {str(g).partition(": ")[0] for g in gaps.get("unresolved_seals") or ()}
    kept = [
        v
        for v in rows
        if not is_own_handle(v)
        and v["entity"] not in operator
        and (v["entity"] not in present or v.get("sealed_from"))
    ]
    return _rows({"vocabulary": kept}), whole


#: What acquaint says of readers it does not know: any of these is a stranger.
_STRANGERS = ("unrecorded", "ambiguous", "not_a_person")
#: The labels of a record whose names its operator may let out by declaring it: not red.
_NAMED_ONCE_DECLARED = ("clear", "green", "amber")


#: What markup puts around a name, or hides in it.
_MARKUP = re.compile(r"[*_`~\[\](){}<>\"'|\u00ad\u200b-\u200f\u2060\ufeff]")


def _bared(text: str) -> str:
    """*text* in lower case, decoded, without markup: how a reader puts it together."""
    text = unicodedata.normalize("NFKC", html.unescape(unquote(text)))
    return _MARKUP.sub("", text).lower()


def _names_a_repository(text: str, names: Iterable[str], *, target: str) -> bool:
    """Whether *text* (:func:`_bared`) has one of *names* as the owner of something, in
    whatever form of path or address; *target* (``owner/repo``) apart.

    >>> says = lambda t: _names_a_repository(_bared(t), ["acme"], target="acme/app")
    >>> [says(t) for t in ("acme/app#3", "ask acme", "Acme: yes", "in clients/acme.")]
    [False, False, False, False]
    >>> [says(t) for t in ("~/q/acme/x", "`acme`/**x**", "acme.github.io/x", "a...acme:x")]
    [True, True, True, True]
    """
    if target:
        its_own = rf"(?<![\w.-]){re.escape(target)}(?:\.git)?(?![\w-]|\.\w|/\.\.)"
        text = re.sub(its_own, " ", text)
    owner = "|".join(re.escape(_bared(name)) for name in names)
    return re.search(rf"(?<!\w)(?:{owner})[\w.-]*(?:\s*[/\\⁄∕]|:\S)", text) is not None


def _is_an_address(term: str) -> bool:
    """An email address or a number: a way to reach somebody, which is no name.

    >>> [_is_an_address(t) for t in ("Acme Labs", "@acme", "ceo@acme.io", "+33 612 345")]
    [False, False, True, True]
    """
    return "@" in term.lstrip("@") or sum(map(str.isdigit, term)) >= 6


def without_own_organisations(
    rows: list[dict],
    audience: Mapping | None,
    *,
    logins: Iterable[str],
    texts: Iterable[str],
    budget: Budget,
) -> list[dict]:
    """``rows`` (of :func:`audience_vocabulary`) without the names of the operator's own
    organisations: those whose GitHub ``logins`` they declared (``own_organisations``).

    This lets names out, so all of it must be said, and nothing assumed:

    - everybody who reads the post is listed, and acquaint has a record of each: an email
      or a direct message, or a GitHub repository whose readers correspond could list.
      Never a group or a channel, whose members nobody lists;
    - acquaint read all its records, and says that the login is that one record's, that
      the record is not labelled red, and that nothing is sealed in it;
    - ``texts`` name no repository of that organisation, under any of its names, but the
      one the post goes to: its name could be private.

    Only names go: an email address or a number in the record is still withheld.

    acquaint is asked only when ``texts`` have a name of a declared organisation, and last:
    without an answer in what is left of ``budget``, the names stay.
    """
    texts, declared = list(texts), {_bare(login) for login in logins}
    if not declared or not isinstance(audience, Mapping):
        return rows
    terms: dict[str, set[str]] = {}
    for v in rows:
        if v["entity"].startswith("org:") and not _is_an_address(v["term"]):
            terms.setdefault(v["entity"], set()).add(v["term"])
    logins_of = {ref: declared & set(map(_bare, names)) for ref, names in terms.items()}
    asked = [
        ref
        for ref, names in terms.items()
        if logins_of[ref] and any(names_term(t, name) for t in texts for name in names)
    ]
    ref = str(audience.get("ref") or "")
    target = ref.partition(":")[2].partition("#")[0].lower()
    read = _bared("\n".join(texts))
    asked = [
        ref for ref in asked if not _names_a_repository(read, terms[ref], target=target)
    ]
    if (
        not asked
        or not audience.get("readers")
        or not isinstance(audience.get("readers_know_each_other"), bool)
        or audience.get("defaulted")
    ):
        return rows
    answer, whole = _disclosure(json.dumps(dict(audience)), budget)
    if answer is None or not whole or answer.get("warnings") != []:
        return rows  # a reader without any address is told of in the warnings only
    judged, gaps, entities = (answer.get(k) for k in ("audience", "gaps", "entities"))
    scopes = ("named", "org") if ref.startswith("github:") else ("named",)
    if (
        not isinstance(judged, Mapping)
        or judged.get("scope") not in scopes  # as acquaint read it
        or any(gaps.get(kind) != [] for kind in _STRANGERS)
        or not isinstance(entities, Mapping)
    ):
        return rows
    own = {
        ref
        for ref in asked
        if (entities.get(ref) or {}).get("label") in _NAMED_ONCE_DECLARED
        and any(_record_of(f"github:{x}", budget) == ref for x in logins_of[ref])
        and _is_unsealed(ref, budget)
    }
    return [v for v in rows if v["entity"] not in own or _is_an_address(v["term"])]


def _cached_vocabulary(cache: Path) -> tuple[list[dict], bool, float]:
    """``(rows, whole, age)`` of the copy kept in ``cache``; no rows when there is none
    younger than ``VOCAB_MAX_AGE``, or when it is damaged."""
    try:
        old = json.loads(cache.read_text())
        rows, age = old["vocabulary"], time.time() - old["checked_at"]
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return [], False, math.inf
    ok = isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
    if not ok or not 0 <= age < VOCAB_MAX_AGE:
        return [], False, math.inf
    return rows, old.get("whole") is True, age


def vocabulary(*, budget: Budget):
    """``(rows, available)``: acquaint's public-audience vocabulary ``[{term, entity}]``, cached ``VOCAB_TTL``.

    When acquaint cannot answer, or could not read one of its records, a copy up to
    ``VOCAB_MAX_AGE`` old serves (with the names acquaint did give). ``available``
    is False when there is nothing usable: no answer, no copy young enough, or an empty
    vocabulary (records not synced to this machine check no name at all). It is False too
    when a record could not be read and no copy serves; the names acquaint did give are
    still returned.
    """
    from_file = _vocabulary_file()
    if from_file is not None:
        return from_file
    cache = cache_dir() / "vocabulary.json"
    rows, was_whole, age = _cached_vocabulary(cache)
    if rows and was_whole and age < VOCAB_TTL:
        return rows, True
    fresh, whole = _fetch_vocabulary(budget)
    if not whole:  # never cached
        # A copy that does not say it is whole is one of an earlier version, which kept
        # partial answers too: its names are looked for, and it is no registry.
        return [*rows, *(fresh or ())], bool(rows) and was_whole
    if not fresh:
        return [], False  # never cached: an empty answer is no registry
    copy = {"checked_at": time.time(), "whole": True, "vocabulary": fresh}
    write_private(cache, json.dumps(copy))
    return fresh, True


def terms_for(vocab, repo):
    """The terms to scan for when posting to ``repo``.

    An org record that the target's owner names is the target itself: all its terms go. A
    person's term equal to the owner goes alone. Short terms and common lowercase words go.
    """
    owner = (repo or "").split("/")[0].lower()
    own_orgs = {
        v.get("entity")
        for v in vocab
        if str(v.get("term", "")).lower() == owner
        and str(v.get("entity", "")).startswith("org:")
    }
    out = []
    for v in vocab:
        term = " ".join(str(v.get("term") or "").split())
        if (
            not term
            or v.get("entity") in own_orgs
            or term.lower() == owner
            or len(term) < MIN_TERM_LEN
        ):
            continue
        if term.isalpha() and term.islower() and is_common(term):
            continue
        if term not in out:
            out.append(term)
    return out
