"""Sweep what a repository already holds: its files, its whole history, its source package.

:func:`pubcheck.check` judges a text before it goes out and :mod:`pubcheck.push` what a push
adds. This looks at what is public already: for each repository every commit message, tag
message and added line that GitHub serves (all branches, all tags, the commits of all pull
requests), the current files, and with ``package`` the newest source package on PyPI.

:func:`sweep_history` gives one JSON-ready line per repository, and never the text it found::

    {"repo": "octo/app", "status": "whole", "names": "checked", "unread": [],
     "counts": {"credential": 1},
     "found": {"credential": {"config.py":
         {"commits": 2, "first": "1a2b3c4d", "current": false, "what": ["github_token"]}}}}

``counts`` is the number of paths of each category. ``commits`` is how many commits (or tags) publish it at that path, ``first`` the oldest of
them, ``current`` whether the default branch's files still hold it (``null``: not known).
``commits`` is 0 for what shows only in a file as a whole, whose lines came one by one.
``what`` names the credential's pattern, and a person or an organisation by an id that is not
their name; a path that itself holds something found is withheld.

``status`` is ``whole``; ``partial`` (out of time or an error: ``unread`` says so); ``failed``
(nothing could be read); ``private`` or ``fork`` (left out). ``names`` says whether the
registry's names were looked for: ``checked``, ``partly`` or ``not checked``. ``refs`` is a
digest of the branches and tags that were read, and ``swept_at`` the time (Unix).

**What a miss and a false alarm cost.** A miss stays public, a false alarm costs a look. So
every detector runs, nothing is masked, and the reader sorts by category and path.

Each repository is cloned to a temporary folder, one at a time; a checkout named instead of
``OWNER/REPO`` is only a source of objects for that clone, so that what it holds and never
pushed is not taken for published. Lines are kept in a private file, and a run that is started
again gives a kept line for a repository read whole that has not changed since.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from pubcheck import sdist
from pubcheck.base import STATE_DIR, STATE_DIR_ENV, Budget, settings, text_hash
from pubcheck.core import detector_context
from pubcheck.detectors import (
    DETECTORS,
    ScannerUnavailable,
    findings,
    scanner_credential,
)
from pubcheck.push import Git, as_text, judged, own_names, published_texts
from pubcheck.sources import cached_visibility, lookup_visibility, origin, vocabulary
from pubcheck.sweep import EXTRA_PATTERNS, GhRunner, gh_json

#: Seconds one repository may take, its clone and its package included.
SWEEP_SECONDS = 600.0
#: Seconds to ask GitHub about one repository, and to ask the registry for its names.
ASK_SECONDS = 20.0
#: A kept line of an unchanged repository is given again for this long: the registry grows.
FRESH_SECONDS = 24 * 3600.0
#: The most repositories ``gh`` lists of one owner.
OWNER_CAP = 4000
HEAD = "HEAD"
#: Where something is when time ran out before the place was known.
NOT_LOCATED = "(not located)"
#: What GitHub serves of a repository's history.
PUBLIC_REFS = re.compile(r"\srefs/(?:heads/.*|tags/.*|pull/\d+/head)$")
PULLS = "+refs/pull/*/head:refs/pull/*/head"
_SLUG = re.compile(r"[A-Za-z0-9][\w-]*/[\w.-]+", re.ASCII)
_EXTRA = {category: re.compile(p) for category, p in EXTRA_PATTERNS.items()}

Found = set[tuple[str, str]]


def github_url(repo: str) -> str:
    """Where ``repo`` is cloned from."""
    return f"https://github.com/{repo}.git"


@dataclass
class _Reading:
    """What one repository's sweep has found so far, and what it could not read."""

    #: ``(category, path)`` to the commits that publish it there, newest first, and what it is
    commits: dict[tuple[str, str], dict[str, None]] = field(default_factory=dict)
    what: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    current: set[tuple[str, str]] = field(default_factory=set)
    #: whether all the current files were read, so that ``current`` can say no
    knows_current: bool = False
    unread: dict[str, None] = field(default_factory=dict)
    whole: bool = True

    def note(self, text: str) -> None:
        """Something was not read; the sweep is whole all the same."""
        self.unread[text] = None

    def cut(self, text: str) -> None:
        """Something was not read that should have been."""
        self.note(text)
        self.whole = False

    def add(self, place: str | None, found: Found) -> None:
        """``place`` is a commit and a path, as :func:`published_texts` writes them."""
        commit, _, path = (place or "").partition(" ")
        for category, what in found:
            key = category, path or NOT_LOCATED
            commits = self.commits.setdefault(key, {})
            if commit == HEAD:
                self.current.add(key)
            elif commit:
                commits[commit] = None
            self.what.setdefault(key, set()).update({what} - {""})

    def report(self, name: Callable[[str], str]) -> dict:
        """``counts`` and ``found``, as the module describes them; ``name`` gives a path as
        it may be written."""
        found: dict[str, dict] = {}
        for (category, path), commits in sorted(self.commits.items()):
            key = category, path
            now = key in self.current
            found.setdefault(category, {})[name(path)] = {
                "commits": len(commits),
                "first": next(reversed(commits), None),
                "current": now or (False if self.knows_current else None),
                "what": sorted(self.what[key]),
            }
        return {"counts": {c: len(paths) for c, paths in found.items()}, "found": found}


def extra_patterns(text: str, ctx: Mapping) -> list[tuple[str, str]]:
    """The patterns of :data:`pubcheck.sweep.EXTRA_PATTERNS`: any machine's home folder."""
    return [(category, "") for category, p in _EXTRA.items() if p.search(text)]


#: What a sweep looks for: all that an attended check does, and any machine's paths.
HISTORY_DETECTORS = (*DETECTORS, extra_patterns)


def entity_id(entity: str) -> str:
    """An id for a record of the registry that does not hold its name.

    >>> entity_id("person:ada")[:7], "ada" in entity_id("person:ada")
    ('person:', False)
    """
    return f"{entity.partition(':')[0]}:{text_hash(entity)[:8]}"


def _finder(
    repo: str, *, vocab, detectors, own: frozenset, end: float, reading: _Reading
) -> Callable[[list[str]], Found]:
    """A function that gives the ``(category, what)`` found in texts, ``what`` fit to report."""
    ctx = detector_context(repo, conf=settings(), cache=cached_visibility(), vocab=vocab)
    ids = {" ".join(str(v["term"]).split()): entity_id(str(v["entity"])) for v in vocab}

    def scanner(text, ctx):
        try:  # as when unattended: a scanner that did not run is said, never passed over
            return scanner_credential(text, {**ctx, "unattended": True})
        except ScannerUnavailable:
            reading.cut("the credential scanner did not run on all of it")
            return []

    scanner.whole_batch = True
    detectors = [scanner if d is scanner_credential else d for d in detectors]
    each = [d for d in detectors if not getattr(d, "whole_batch", False)]
    together = [d for d in detectors if getattr(d, "whole_batch", False)]

    def asked(texts: list[str], detectors: Sequence) -> Found:
        left = Budget(max(end - time.monotonic(), 0))
        hits = findings(texts, {**ctx, "budget": left}, detectors=detectors)
        # a credential's term is the name of its pattern; any other is the text
        what = {"registry": ids.get, "credential": lambda term: term}
        return {
            (category, what.get(category, lambda term: "")(term) or "")
            for category, term in hits
            if not (category == "registry" and term.lower() in own)
        }

    answers: dict[str, Found] = {}  # a history holds the same text many times

    def find(texts: list[str]) -> Found:
        out = asked(texts, together)
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
            if digest not in answers:
                answers[digest] = asked([text], each)
            out |= answers[digest]
        return out

    return find


def _current_files(git: Git, note: Callable) -> Iterator[tuple[str, str]]:
    """``(place, text)`` of each file of the default branch, its name first."""
    listed = git("ls-tree", "-r", "-z", HEAD)
    if listed is None:
        note("the current files could not be listed")
        return
    with git.objects() as read:
        for entry in filter(None, listed.split(b"\0")):
            about, _, path = entry.partition(b"\t")
            _, kind, name = about.decode().split()
            if kind == "blob":
                path = path.decode("utf-8", "replace")
                yield f"{HEAD} {path}", f"{path}\n{as_text(read(name)[1]) or ''}"


def _spelled_out(path: str) -> str:
    """The words of a path, as a name in it would be written in a text.

    >>> _spelled_out("notes/ada_lovelace-AdaLovelace.txt")
    'notes ada lovelace Ada Lovelace txt'
    """
    return re.sub(r"[\W_]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", path)).strip()


def _namer(find: Callable[[list[str]], Found]) -> Callable[[str], str]:
    """A function that gives a path as it may be reported: withheld when it holds a finding."""
    shown: dict[str, str] = {}

    def name(path: str) -> str:
        if path not in shown:
            hidden = sum(v.startswith("(name withheld") for v in shown.values())
            holds = find([path, _spelled_out(path)])
            shown[path] = f"(name withheld {hidden + 1})" if holds else path
        return shown[path]

    return name


def _remote_refs(git: Git, url: str) -> str | None:
    """A digest of what GitHub serves of the history; ``None`` when it does not answer."""
    listed = git("ls-remote", url)
    if listed is None:
        return None
    lines = listed.decode("utf-8", "replace").splitlines()
    return text_hash(*sorted(x for x in lines if PUBLIC_REFS.search(x) or "\tHEAD" in x))


def _clone(url: str, folder: Path, *, git: Git, reference, end: float) -> Git | None:
    """A bare clone of all that is public, pull requests' commits too."""
    borrow = ["--reference-if-able", str(reference)] if reference else []
    if git("clone", "-q", "--bare", *borrow, url, str(folder)) is None:
        return None
    clone = Git(folder, end, seconds=git.seconds)
    return clone if clone("fetch", "-q", url, PULLS) is not None else None


def _read_repository(git: Git, reading: _Reading, find: Callable, *, end: float) -> None:
    """Read the current files, then the whole history."""
    listed = git("for-each-ref", "--format=%(objectname)")
    if listed is None:
        raise RuntimeError("the refs could not be listed")
    tips = list(dict.fromkeys(listed.decode().split()))
    if not tips:  # an empty repository
        reading.knows_current = True
        return
    unlisted: list[str] = []
    for place, found in judged(_current_files(git, unlisted.append), find, end=end):
        reading.add(place, found)
    for text in unlisted:
        reading.cut(text)
    reading.knows_current = not unlisted
    history = published_texts(tips, [], git=git, note=reading.note, renames=False)
    for place, found in judged(history, find, end=end):
        reading.add(place, found)


def _read_package(
    git: Git,
    reading: _Reading,
    find: Callable,
    *,
    end: float,
    fetch: Callable,
    about: dict,
) -> None:
    """Read the newest source package of the repository; ``about`` gets its name and version."""
    name = sdist.project_name(lambda path: git.text("show", f"{HEAD}:{path}"))
    if name is None:
        reading.note("the repository names no package")
        return
    about["name"] = name
    if (newest := sdist.newest_source_package(name, fetch=fetch)) is None:
        reading.note("not on PyPI")
        return
    about["version"], url = newest
    if url is None:
        reading.note("its newest release has no source package")
        return

    def texts():
        for path, content in sdist.packaged_files(fetch(url)):
            text = as_text(content)
            if text is None:
                reading.note("binary files checked by name only")
            yield f"{HEAD} {path}", f"{path}\n{text or ''}"

    for place, found in judged(texts(), find, end=end):
        reading.add(place, found)


def _package_line(about: dict, reading: _Reading, name: Callable[[str], str]) -> dict:
    """The report's ``package``: by category and path only, a package has no commits."""
    report = reading.report(name)
    found = {
        category: {path: {"what": entry["what"]} for path, entry in paths.items()}
        for category, paths in report["found"].items()
    }
    return {
        **about,
        "unread": list(reading.unread),
        "counts": report["counts"],
        "found": found,
    }


@contextmanager
def _guarded(reading: _Reading, what: str, *, seconds: float) -> Iterator[None]:
    """What goes wrong is noted, by its type only: an error's message can echo the text."""
    try:
        yield
    except (TimeoutError, subprocess.TimeoutExpired):
        reading.cut(f"{what}: {seconds:.0f} seconds were not enough")
    except Exception as error:
        reading.cut(f"{what}: not all of it was read ({type(error).__name__})")


def sweep_repository(
    repo: str,
    *,
    reference=None,
    seconds: float = SWEEP_SECONDS,
    package: bool = False,
    vocab: Sequence[Mapping] = (),
    detectors: Sequence = HISTORY_DETECTORS,
    url_of: Callable[[str], str] = github_url,
    fetch: Callable = sdist.fetch,
    kept: Callable[[str], dict | None] = lambda refs: None,
) -> dict:
    """The line of one repository (see the module), whatever its visibility; never raises for
    what goes wrong on the way.

    ``reference`` is a checkout to take objects from, ``vocab`` the registry's rows, and
    ``kept`` gives the line kept for a repository whose refs have a digest, if any.
    """
    end = time.monotonic() + seconds
    reading, line = _Reading(), {"status": "failed", "refs": None}
    url = url_of(repo)
    with (
        tempfile.TemporaryDirectory(
            prefix="pubcheck-", ignore_cleanup_errors=True
        ) as tmp,
        _guarded(reading, "the repository", seconds=seconds),
    ):
        git = Git(tmp, end, seconds=seconds)
        if (refs := _remote_refs(git, url)) is None:
            reading.cut("GitHub did not answer for this repository")
        elif before := kept(refs):
            return before
        elif (
            clone := _clone(url, Path(tmp) / "r", git=git, reference=reference, end=end)
        ) is None:
            reading.cut("the repository could not be cloned")
        else:
            find = _finder(
                repo,
                vocab=vocab,
                detectors=detectors,
                own=own_names(repo, git=git),
                end=end,
                reading=reading,
            )
            name = _namer(find)
            extra = {}
            if package:  # first: it is small, and a history may take all the time
                about, packed = {}, _Reading()
                with _guarded(packed, "the package", seconds=seconds):
                    ask = partial(fetch, end=end)
                    _read_package(clone, packed, find, end=end, fetch=ask, about=about)
                extra["package"] = _package_line(about, packed, name)
                reading.whole = reading.whole and packed.whole
            with _guarded(reading, "the repository", seconds=seconds):
                _read_repository(clone, reading, find, end=end)
            status = "whole" if reading.whole else "partial"
            line = {"status": status, "refs": refs, **reading.report(name), **extra}
    return {**line, "unread": list(reading.unread)}


def owned_repositories(owner: str, *, gh: GhRunner = gh_json) -> dict[str, bool]:
    """The public repositories of ``owner``, each with whether it is a fork."""
    fields = ("--json", "nameWithOwner,isFork")
    listed = gh(
        ("repo", "list", owner, "--visibility", "public", "--limit", str(OWNER_CAP))
        + fields
    )
    if not isinstance(listed, list):
        raise RuntimeError(f"gh could not list the repositories of {owner}")
    if len(listed) >= OWNER_CAP:
        raise RuntimeError(f"{owner} has more than {OWNER_CAP} repositories: name them")
    return {row["nameWithOwner"]: row["isFork"] for row in listed}


def target(named: str) -> tuple[str, Path | None]:
    """``(OWNER/REPO, its checkout or None)`` of what a caller names: a repository, or the
    path of a checkout, written with a leading ``.``, ``/`` or ``~``.

    >>> target("octo/app")
    ('octo/app', None)
    >>> target("octo")
    Traceback (most recent call last):
        ...
    ValueError: not OWNER/REPO, nor the path of a checkout of a GitHub repository: octo
    """
    if named[:1] in (".", "/", "~"):
        folder = Path(named).expanduser().resolve()
        slug = origin(str(folder), budget=Budget(ASK_SECONDS))[0]
        if slug:
            return slug, folder
    elif _SLUG.fullmatch(named):
        return named, None
    raise ValueError(
        f"not OWNER/REPO, nor the path of a checkout of a GitHub repository: {named}"
    )


def default_out() -> Path:
    """Where the lines are kept: beside the check's own log, never in a checkout."""
    folder = os.environ.get(STATE_DIR_ENV) or STATE_DIR
    return Path(folder).expanduser() / "history.jsonl"


def _kept_lines(out: Path) -> dict[str, dict]:
    """The last line kept of each repository; a damaged line is passed over."""
    kept = {}
    for text in out.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(text)
            kept[line["repo"].lower()] = line
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return kept


def _still_good(line: Mapping, refs: str, *, names: str, package: bool, after: float):
    """Whether a kept line answers what is asked now."""
    return (
        line.get("status") == "whole"
        and line.get("refs") == refs
        and line.get("names") == names
        and (not package or "package" in line)
        and line.get("swept_at", 0) > after
    )


def sweep_history(
    repos: Iterable[str] = (),
    *,
    owners: Iterable[str] = (),
    out: str | Path | None = None,
    package: bool = False,
    fresh_seconds: float = FRESH_SECONDS,
    gh: GhRunner = gh_json,
    **options,
) -> Iterator[dict]:
    """The line of each of ``repos`` and of the public repositories of ``owners``, as soon as
    it is known.

    ``out`` is the file the lines are kept in (:func:`default_out`), made readable by its
    owner only; a repository read whole less than ``fresh_seconds`` ago and unchanged since is
    not read again. A private repository, and an owner's fork (the history of another
    project), is left out with a line that says so; a fork named in ``repos`` is read.
    ``options`` go to :func:`sweep_repository`.
    """
    targets = [target(named) for named in repos]
    forks = {}
    for owner in owners:
        forks.update(owned_repositories(owner, gh=gh))
    named = {repo.lower() for repo, _ in targets}
    targets += [(repo, None) for repo in forks if repo.lower() not in named]
    out = Path(out) if out else default_out()
    out.parent.mkdir(parents=True, exist_ok=True)
    # owner only: it says where the secrets are
    os.close(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600))
    os.chmod(out, 0o600)
    lines = _kept_lines(out)
    vocab, all_names = vocabulary(budget=Budget(ASK_SECONDS))
    names = "checked" if all_names else "partly" if vocab else "not checked"
    for repo, reference in dict(targets).items():
        before = lines.get(repo.lower(), {})
        good = partial(
            _still_good,
            before,
            names=names,
            package=package,
            after=time.time() - fresh_seconds,
        )
        if forks.get(repo) and repo.lower() not in named:
            line = {"status": "fork"}
        elif lookup_visibility(repo, {}, budget=Budget(ASK_SECONDS)) is True:
            line = {"status": "private"}
        else:
            line = sweep_repository(
                repo,
                reference=reference,
                package=package,
                vocab=vocab,
                kept=lambda refs: before if good(refs) else None,
                **options,
            )
        if line is not before:
            line = {"repo": repo, "names": names, "swept_at": int(time.time()), **line}
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        yield line


def exit_code(lines: Iterable[Mapping]) -> int:
    """0 nothing found, 1 something found, 2 a repository was not read whole.

    >>> exit_code([]), exit_code([{"status": "whole", "counts": {"credential": 1}}])
    (0, 1)
    >>> exit_code([{"status": "partial", "counts": {}}, {"status": "private"}])
    2
    """
    code = 0
    for line in lines:
        if line["status"] in ("partial", "failed"):
            return 2
        if line.get("counts") or line.get("package", {}).get("counts"):
            code = 1
    return code
