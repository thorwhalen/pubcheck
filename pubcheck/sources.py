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

import json
import os
import re
import shutil
import time
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pubcheck.base import Budget, cache_dir, write_private
from pubcheck.detectors import MIN_TERM_LEN, is_common

VISIBILITY_CACHE_ENV = "PRIV_VISIBILITY_CACHE_DIR"  # the shared cache's own name
VISIBILITY_TTL = 24 * 60 * 60
VOCAB_FILE_ENV = "PUBLIC_TEXT_GUARD_VOCAB_FILE"
VOCAB_TTL = 60 * 60
VOCAB_MAX_AGE = (
    7 * 24 * 60 * 60
)  # an old copy serves when acquaint cannot answer, up to this age
COMPANION_TTL = 24 * 60 * 60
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


def cached_visibility(*, now=None, directory=None):
    """``{slug (lowercase): is_private}`` from every fresh entry of the shared visibility cache."""
    now = time.time() if now is None else now
    d = directory or _visibility_dir()
    out = {}
    try:
        files = list(d.glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        slug = data.get("slug") or parse_slug(data.get("remote", ""))
        checked, private = data.get("checked_at"), data.get("is_private")
        if slug and isinstance(private, bool) and isinstance(checked, (int, float)):
            if 0 <= now - checked < VISIBILITY_TTL:
                out[slug.lower()] = private
    return out


def gh_repo_view(slug, *, budget: Budget):
    """``True`` private, ``False`` public, ``"missing"`` no such repo, ``None`` unknown."""
    if not shutil.which("gh"):
        return None
    r = budget.run(
        ["gh", "repo", "view", slug, "--json", "isPrivate", "-q", ".isPrivate"]
    )
    if r is None:
        return None
    if r.returncode == 0:
        return {"true": True, "false": False}.get(r.stdout.strip())
    return "missing" if "Could not resolve to a Repository" in r.stderr else None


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
    """``{slug (lowercase): {exists, checked_at}}``: the answers of the last day."""
    try:
        known = json.loads((cache_dir() / "companions.json").read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(known, dict):
        return {}
    now = time.time()
    return {
        slug: hit
        for slug, hit in known.items()
        if isinstance(hit, dict) and 0 <= now - hit.get("checked_at", 0) < COMPANION_TTL
    }


def _remember(answers: Mapping, cache) -> None:
    """Record :func:`gh_repo_view` answers by slug: visibility in ``cache`` and the shared
    cache, existence (a missing repository included) for a day. ``None`` is no answer."""
    known, now = _existence(), time.time()
    for slug, answer in answers.items():
        if answer is None:
            continue
        if isinstance(answer, bool):
            cache[slug.lower()] = answer
            write_visibility(slug, answer)
        known[slug.lower()] = {"exists": answer != "missing", "checked_at": now}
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
    _remember({slug: answer}, cache)
    return answer != "missing"


# ---- the repositories a text names ----

_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_SLUG = rf"(?P<slug>{_OWNER}/[\w.-]{{1,100}})"
#: A slug that can only be a repository: in a GitHub address, or with an issue or a commit.
_SURE_SLUG = re.compile(
    rf"(?:github\.com(?::|/repos/|/)|githubusercontent\.com/|ghcr\.io/|(?<![\w./-])repos/)"
    rf"{_SLUG}(?![\w.-])"
    rf"|(?<![\w./-]){_SLUG.replace('slug', 'marked')}(?![\w.-])"
    r"(?=[#@]\w|/(?:issues|pull|discussions|commit|tree|blob|actions|releases|wiki)\b)",
    re.ASCII | re.I,
)
#: Any other ``a/b`` that is not a piece of a longer path: a repository, a file, "and/or".
_MAYBE_SLUG = re.compile(rf"(?<![\w./~$-])@?{_SLUG}(?![\w.-]|/\w)", re.ASCII)
#: What a file's name ends with, and a repository's seldom does.
_FILE_ENDING = re.compile(r"\.(?!git$|js$|io$)[a-z]{1,5}$", re.I)
#: The most lookups one check makes for the repositories its text names, and their seconds.
NAMED_LOOKUPS = 5
NAMED_SECONDS = 4.0


def named_slugs(texts: Iterable[str], *, owners: Iterable[str] = ()) -> list[str]:
    """The ``owner/repo`` slugs ``texts`` name, each once, the surest to be a repository
    first: in a GitHub address or with an issue number, then by one of ``owners`` (those
    already known to have repositories), then any other, and last what reads like a file, a
    package scope or two plain words.

    >>> named_slugs(["either/or, see src/main.py, clientco/merger and acme/vault#12. 3/4"])
    ['acme/vault', 'clientco/merger', 'either/or', 'src/main.py']
    >>> named_slugs(["https://github.com/acme/vault.git, x/y/z and me/notes."], owners=["Me"])
    ['acme/vault', 'me/notes']
    """
    owners = {o.lower() for o in owners}
    found: dict[str, tuple[int, str]] = {}

    def add(slug, rank):
        slug = slug.rstrip(".")
        slug = slug[:-4] if slug.lower().endswith(".git") else slug
        owner, _, name = slug.partition("/")
        if not name.strip(".") or (owner.isdigit() and name.isdigit()):
            return
        if rank and owner.lower() in owners:
            rank = 1
        if slug.lower() not in found or rank < found[slug.lower()][0]:
            found[slug.lower()] = (rank, slug)

    for text in texts:
        for m in _SURE_SLUG.finditer(text):
            add(m["slug"] or m["marked"], 0)
        for m in _MAYBE_SLUG.finditer(text):
            owner, _, name = m["slug"].rstrip(".").partition("/")
            unlikely = (
                m.group(0).startswith("@")
                or _FILE_ENDING.search(name)
                or (is_common(owner) and is_common(name))
            )
            add(m["slug"], 3 if unlikely else 2)
    return [slug for _, slug in sorted(found.values(), key=lambda pair: pair[0])]


def look_up_named(
    texts: Iterable[str],
    cache,
    *,
    budget: Budget,
    owners: Iterable[str] = (),
    skip_owners: Iterable[str] = (),
    limit: int = NAMED_LOOKUPS,
    seconds: float = NAMED_SECONDS,
) -> None:
    """Add to ``cache`` the visibility of the repositories ``texts`` name and it does not
    know: at most ``limit`` of them (:func:`named_slugs`' first), asked at once, within
    ``seconds`` of ``budget``. Those of ``skip_owners`` are not asked about.

    A repository GitHub does not show this account is remembered as missing for a day; one
    that could not be asked in time stays unknown, and the budget's report says so.
    """
    known, skipped = _existence(), {o.lower() for o in skip_owners}
    owners = {*owners, *(slug.partition("/")[0] for slug in cache)}
    asked = [
        slug
        for slug in named_slugs(texts, owners=owners)
        if slug.lower() not in cache
        and slug.partition("/")[0].lower() not in skipped
        and known.get(slug.lower(), {}).get("exists") is not False
    ][:limit]
    if not asked:
        return
    share = Budget(budget.left(seconds))
    with ThreadPoolExecutor(len(asked)) as pool:
        answers = pool.map(lambda slug: gh_repo_view(slug, budget=share), asked)
        _remember(dict(zip(asked, answers)), cache)
    budget.lookups += share.lookups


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


def _disclosure(audience: str, budget: Budget) -> dict | None:
    """acquaint's disclosure answer for ``audience`` (JSON), or ``None`` when it has none
    (not installed, out of time, a failure, an answer without a vocabulary, or with a row
    that does not say which term of which record it withholds)."""
    exe = _acquaint()
    if not exe:
        return None
    r = budget.run([exe, "disclosure", "--audience", audience, "--json"])
    if r is None or r.returncode != 0:
        return None
    try:
        answer = json.loads(r.stdout)
    except ValueError:
        return None
    if not isinstance(answer, dict) or not isinstance(answer.get("vocabulary"), list):
        return None
    for row in answer["vocabulary"]:
        if not isinstance(row, dict):
            return None
        if not all(isinstance(row.get(k), str) for k in ("term", "entity")):
            return None
    return answer


def _record_of(address: str, budget: Budget) -> str | None:
    """The one record acquaint says owns ``address`` (``github:octocat``), as its vocabulary
    names it (``person:ada``); ``None`` when there is none, several, or no answer."""
    exe = _acquaint()
    r = budget.run([exe, "resolve", address, "--json"]) if exe else None
    if r is None or r.returncode != 0:
        return None
    try:
        answer = json.loads(r.stdout)
        owners = {m["key"] for m in answer["matches"]} if answer["ok"] is True else set()
    except (ValueError, KeyError, TypeError):
        return None
    kind, _, slug = str(owners.pop()).partition("/") if len(owners) == 1 else ("",) * 3
    return f"person:{slug}" if kind == "people" and slug else None


def _rows(answer: Mapping) -> list[dict]:
    """The ``{term, entity}`` rows of a disclosure answer's vocabulary."""
    return [{"term": v["term"], "entity": v["entity"]} for v in answer["vocabulary"]]


def _fetch_vocabulary(budget: Budget):
    answer = _disclosure(PUBLIC_AUDIENCE, budget)
    return None if answer is None else _rows(answer)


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


def audience_vocabulary(audience: Mapping | None, *, budget: Budget):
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
    that only shares the handle).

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
    answer = _disclosure(json.dumps(dict(audience)), budget)
    if answer is None or not answer.get("entities"):
        return [], False
    entities, people, gaps = (answer.get(k) for k in ("entities", "people", "gaps"))
    if not all(isinstance(part, dict) for part in (entities, people, gaps)):
        return [], False
    rows = answer["vocabulary"]
    own = {
        str(r["handle"]).lower(): f"{r.get('channel')}:{r['handle']}"
        for r in readers
        if r.get("is_self") is True and r.get("handle")
    }
    # asked only when a withheld term is the operator's handle
    withheld = {v["term"].lower().lstrip("@") for v in rows} & set(own)
    operator = {_record_of(own[handle], budget) for handle in withheld} - {None}
    present = set()
    if audience["readers_know_each_other"] is True:
        present = {f"person:{slug}" for slug in people}
        present -= {ref for ref, e in entities.items() if (e or {}).get("sealed_from")}
        # "person:ada: <the seal that names nobody>"
        present -= {str(g).partition(": ")[0] for g in gaps.get("unresolved_seals") or ()}
    kept = [
        v
        for v in rows
        if not (v["term"].lower() in own and v["entity"].startswith("person:"))
        and v["entity"] not in operator
        and (v["entity"] not in present or v.get("sealed_from"))
    ]
    return _rows({"vocabulary": kept}), not gaps.get("unreadable")


def vocabulary(*, budget: Budget):
    """``(rows, available)``: acquaint's public-audience vocabulary ``[{term, entity}]``, cached ``VOCAB_TTL``.

    When acquaint cannot answer, a copy up to ``VOCAB_MAX_AGE`` old serves. ``available``
    is False when there is nothing usable: no answer, no copy young enough, or an empty
    vocabulary (records not synced to this machine check no name at all).
    """
    from_file = _vocabulary_file()
    if from_file is not None:
        return from_file
    cache = cache_dir() / "vocabulary.json"
    old = None
    try:
        old = json.loads(cache.read_text())
        if 0 <= time.time() - old["checked_at"] < VOCAB_TTL and old["vocabulary"]:
            return old["vocabulary"], True
    except (OSError, ValueError, KeyError, TypeError):
        pass
    fresh = _fetch_vocabulary(budget)
    if fresh is None:
        try:
            young = 0 <= time.time() - old["checked_at"] < VOCAB_MAX_AGE
            rows = old["vocabulary"] if young else None
        except (KeyError, TypeError):
            rows = None
        return (rows, True) if rows else ([], False)
    if not fresh:
        return [], False  # never cached: an empty answer is no registry
    write_private(cache, json.dumps({"checked_at": time.time(), "vocabulary": fresh}))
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
