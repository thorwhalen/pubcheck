"""Sweep what a repository already holds: its files, its whole history, its source package.

:func:`pubcheck.check` judges a text before it goes out and :mod:`pubcheck.push` what a push
adds. This looks at what is public already: for each repository every commit message, tag
message and added line that GitHub serves (all branches, tags and notes with their
names, the commits of all pull requests), the current files, and with ``package`` the newest source package on PyPI.

:func:`sweep_history` gives one JSON-ready line per repository, and never the text it found::

    {"repo": "octo/app", "status": "whole", "names": "checked", "unread": [],
     "counts": {"credential": 1},
     "found": {"credential": {"config.py": {"github_token":
         {"commits": 2, "first": "1a2b3c4d", "current": false}}}}}

A finding is a category, a path and what was found there: a credential's pattern, ``person:``
or ``org:`` and an id for a name of the registry, ``text:`` and an id for a phrase or a path. An
id is made with a key kept on this machine: it is the same from one run to the next, so that
two reports can be compared, and tells nobody else what it stands for. A path that holds what
was found, or a part of a name found in its file, is replaced by an id too.

``commits`` is how many commits (or tags) publish the finding, ``first`` the oldest of them;
0 and ``null`` for what shows only in a file as a whole, whose lines came one by one.
``current`` says whether the default branch's file, read whole as it is now, shows it (``null``:
not known, or a message). ``counts`` is the number of findings of each category.

``status`` is ``whole``; ``partial`` (out of time or an error: ``unread`` says so, or the
package's own ``unread``); ``failed``
(nothing could be read); ``private`` or ``fork`` (left out). ``names`` says whether the
registry's names were looked for: ``checked``, ``partly`` or ``not checked``. ``refs`` and
``rules`` are digests of what was there to read and of what it was read with, and ``swept_at``
the time (Unix).

**What a miss and a false alarm cost.** A miss stays public, a false alarm costs a look. So
every detector runs, nothing is masked, and the reader sorts by category and path. One thing is
not seen: a text whose lines came in separate commits and which is no longer in the current
files, since each commit is read by the lines it adds.

Each repository is cloned to a temporary folder, one at a time; a checkout named instead of
``OWNER/REPO`` only lends objects to that clone, so that what it holds and never pushed is not
taken for published. Lines are kept in a private file, and a run that is started again gives a
kept line for a repository read whole that has not changed since.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from functools import partial
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from urllib.parse import unquote

from pubcheck import sdist
from pubcheck.base import (
    STATE_DIR,
    STATE_DIR_ENV,
    Budget,
    settings,
    text_hash,
)
from pubcheck.core import detector_context
from pubcheck.detectors import (
    DETECTORS,
    ScannerUnavailable,
    credential,
    findings,
    is_scanner_finding,
    private_ref,
    registry,
    scanner_credential,
)
from pubcheck.push import (
    MESSAGE,
    Git,
    as_text,
    judged,
    own_names,
    published_texts,
    tree_texts,
)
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
#: GitHub's own trial merges of open pull requests: served, but nobody's text.
TRIAL_MERGES = re.compile(r"\srefs/pull/\d+/merge$")
ALL_REFS = ("+refs/*:refs/*", "^refs/pull/*/merge")
#: Places that are in no file: messages, and the names of the refs themselves.
MESSAGES = (MESSAGE, "(tag message)")
REF_NAME = "(branch or tag name)"
NO_FILE = (*MESSAGES, REF_NAME, NOT_LOCATED, "(tagged file)")
KEY_FILE = "history.key"
KEY_BYTES = 16
#: A name of so many letters is looked for inside the words of a path too.
LONG_NAME = 8
#: Letters that do not come apart into a plain one and its accent.
PLAIN = str.maketrans(
    {"\u00f8": "oe", "\u00e6": "ae", "\u0153": "oe", "\u0142": "l", "\u0131": "i"}
    | {"\u0111": "d", "\u00f0": "d", "\u00fe": "th"}
    | {"\u00d8": "Oe", "\u00c6": "Ae", "\u0152": "Oe", "\u0141": "L"}
    | {"\u0110": "D", "\u00d0": "D", "\u00de": "Th"}
)
#: A long run of letters and digits: more likely a key, whatever its form, than a name.
OPAQUE = re.compile(r"(?=[A-Za-z]*[0-9])(?=[0-9]*[A-Za-z])[A-Za-z0-9]{16,}")
#: Pieces between underscores that are looked at together.
PIECES = 12
#: What the words of a path are searched for: the others look for sentences.
PATH_DETECTORS = (registry, private_ref, credential)
ENTITY_KINDS = ("person", "org", "project")
_SLUG = re.compile(r"[A-Za-z0-9][\w-]*/[\w.-]+", re.ASCII)
_EXTRA = {category: re.compile(p) for category, p in EXTRA_PATTERNS.items()}

#: Findings as ``(category, what, term)``: ``term`` is the text found, and never leaves here.
Found = set[tuple[str, str, str]]


def github_url(repo: str) -> str:
    """Where ``repo`` is cloned from."""
    return f"https://github.com/{repo}.git"


@dataclass
class _Reading:
    """What one repository's sweep has found so far, and what it could not read."""

    #: ``(category, path, what)`` to the commits that publish it there, newest first
    commits: dict[tuple[str, str, str], dict[str, None]] = field(default_factory=dict)
    current: set[tuple[str, str, str]] = field(default_factory=set)
    #: the names in each file, and what a scanner found, ``(category, term)``: its path
    #: may hold them too
    names: dict[str, set[tuple[str, str]]] = field(default_factory=dict)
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
        path = path or NOT_LOCATED
        for category, what, term in found:
            key = category, path, what
            commits = self.commits.setdefault(key, {})
            if commit == HEAD or path == REF_NAME:
                self.current.add(key)
            if commit and commit != HEAD:
                commits[commit] = None
            by_scanner = is_scanner_finding((category, term))
            if by_scanner or category in ("registry", "private-ref"):
                self.names.setdefault(path, set()).add((category, term))

    def report(self, shown: Callable[[str, Iterable], str]) -> dict:
        """``counts`` and ``found``, as the module describes them; ``shown`` gives a path as
        it may be written, from the path and the names found in the file."""
        found: dict[str, dict] = {}
        counts: dict[str, int] = {}
        paths_told = {
            path: path if path in NO_FILE else shown(path, self.names.get(path, ()))
            for path in {path for _, path, _ in self.commits}
        }
        for key, commits in sorted(self.commits.items()):
            category, path, what = key
            known = self.knows_current and path not in (*MESSAGES, NOT_LOCATED)
            paths = found.setdefault(category, {})
            paths.setdefault(paths_told[path], {})[what] = {
                "commits": len(commits),
                "first": next(reversed(commits), None),
                "current": key in self.current or (False if known else None),
            }
            counts[category] = counts.get(category, 0) + 1
        return {"counts": counts, "found": found}


def extra_patterns(text: str, ctx: Mapping) -> list[tuple[str, str]]:
    """The patterns of :data:`pubcheck.sweep.EXTRA_PATTERNS`: any machine's home folder."""
    return [(c, m.group(0)) for c, p in _EXTRA.items() for m in p.finditer(text)]


#: What a sweep looks for: all that an attended check does, and any machine's paths.
HISTORY_DETECTORS = (*DETECTORS, extra_patterns)


def _state_dir() -> Path:
    return Path(os.environ.get(STATE_DIR_ENV) or STATE_DIR).expanduser()


def machine_key() -> bytes:
    """The key of this machine's ids, made at the first use."""
    file = _state_dir() / KEY_FILE
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile("w", dir=file.parent) as new:  # owner only
            new.write(secrets.token_hex(KEY_BYTES))
            new.flush()
            with suppress(FileExistsError):  # another run was first: its key counts
                os.link(new.name, file)
    key = file.read_bytes()
    if len(key) < KEY_BYTES:
        raise RuntimeError(f"{KEY_FILE} beside the log holds no key: move it away")
    return key


def _told(category: str, term: str, *, kinds: Mapping[str, str], id_of: Callable) -> str:
    """What is said of a finding, never its text."""
    if category == "credential":  # its term is the name of the pattern
        return term
    if category == "person-profile":
        return "a description of a person"
    if category == "registry":
        entity = kinds.get(term, "")
        kind, colon, _ = entity.partition(":")
        return f"{kind if colon and kind in ENTITY_KINDS else 'record'}:{id_of(entity)}"
    return f"text:{id_of(term)}"


def _words(text: str) -> list[str]:
    """The words of a name or a path, however it writes them: letters without accents, in one
    case, and digits apart.

    >>> _words("notes/Zo\u00eb_Mueller-AdaLOVELACE%20XMLFile2.txt")
    ['notes', 'zoe', 'mueller', 'ada', 'lovelace', 'xml', 'file', '2', 'txt']
    """
    text = unicodedata.normalize("NFKD", unquote(text)).translate(PLAIN)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text).casefold()
    return re.findall(r"[^\W\d_]+|\d+", text)


def _spellings(text: str) -> tuple[list[str], list[str]]:
    """The words of ``text``, and the same with no e, which an umlaut is written with or
    without; the words themselves again when too little would be left to tell a name by.

    >>> _spellings("Zoe M\u00fcller")[1] == _spellings("zoe-mueller")[1] == ["zo", "mullr"]
    True
    >>> _spellings("Lee Dee")
    (['lee', 'dee'], ['lee', 'dee'])
    """
    words = _words(text)
    short = [word.replace("e", "") for word in words]
    return words, short if all(short) and len("".join(short)) > 3 else words


def _touched(path: str) -> str:
    """The pieces of ``path`` from one underscore on, some together or to its end, and what
    follows each dash: a credential's pattern does not see one that these touch.

    >>> _touched("old_gh_key").split()
    ['old', 'old_gh', 'old_gh_key', 'gh', 'gh_key', 'key']
    >>> _touched("old-gh-key").split()
    ['old-gh-key', 'gh-key', 'key']
    """
    parts = path.split("_")
    last = len(parts)
    pieces = (
        "_".join(parts[i:j])
        for i in range(last)
        for j in sorted({*range(i + 1, min(i + PIECES, last) + 1), last})
    )
    return "\n".join([*pieces, *(path[dash.end() :] for dash in re.finditer("-+", path))])


def _is_in(name: list[str], path: list[str]) -> bool:
    """Whether the words of ``path`` hold those of ``name``, one after the other; run together
    with others only when the name is long enough not to be a part of some word.

    >>> path = _words("cv/zed_quux.txt")
    >>> _is_in(["zed", "quux"], path), _is_in(["cv", "quux"], path), _is_in(["ed"], path)
    (True, False, False)
    """
    joined = "".join(name)
    # one letter less: the e of an umlaut may be gone
    return f" {' '.join(name)} " in f" {' '.join(path)} " or (
        len(joined) >= LONG_NAME - 1 and joined in "".join(path)
    )


class _Finder:
    """What is found in the texts of one repository, and how much of a path may be told."""

    def __init__(
        self, repo: str, *, vocab, detectors, own, end: float, reading: _Reading, id_of
    ):
        self.own, self.end, self.reading, self.id_of = own, end, reading, id_of
        conf, cache = settings(), cached_visibility()
        self.ctx = detector_context(repo, conf=conf, cache=cache, vocab=vocab)
        self.kinds = {" ".join(str(v["term"]).split()): str(v["entity"]) for v in vocab}
        #: the names of several words, which a path may write in ways no text does
        names = {t: _spellings(t) for t in self.ctx["terms"] if t.lower() not in own}
        self.names = {term: both for term, both in names.items() if len(both[0]) > 1}
        self.each = [d for d in detectors if d is not scanner_credential]
        self.in_paths = [d for d in detectors if d in PATH_DETECTORS]
        scanner = partial(self._scanner)
        scanner.whole_batch = True  # each text on lines of its own
        self.scanners = [scanner] if scanner_credential in detectors else []
        #: how often the scanner did not run
        self.gaps = 0
        self.answers: dict[bytes, Found] = {}  # a history holds a text many times

    def _scanner(self, text, ctx):
        try:  # as when unattended: a scanner that did not run is said, never passed over
            return scanner_credential(text, {**ctx, "unattended": True})
        except ScannerUnavailable:
            self.gaps += 1
            self.reading.cut("the credential scanner did not run on all of it")
            return []

    def _asked(self, texts: list[str], detectors: Sequence) -> Found:
        left = Budget(max(self.end - time.monotonic(), 0))
        hits = findings(texts, {**self.ctx, "budget": left}, detectors=detectors)
        return {
            self._found(category, term)
            for category, term in hits
            if not (category == "registry" and term.lower() in self.own)
        }

    def _found(self, category: str, term: str) -> tuple[str, str, str]:
        told = _told(category, term, kinds=self.kinds, id_of=self.id_of)
        return category, told, term

    def _scanned(self, texts: list[str]) -> Iterator[tuple[str, Found]]:
        """What the scanner finds in each text: a process per half, not one per text."""
        hits = set()
        if texts and self.scanners:
            hits = self._asked(texts, self.scanners)
        if hits and len(texts) > 1:
            half = len(texts) // 2
            yield from self._scanned(texts[:half])
            yield from self._scanned(texts[half:])
        else:
            yield from ((text, hits) for text in texts)

    def __call__(self, texts: list[str]) -> Found:
        keys = {
            text: hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()
            for text in texts
        }
        out: Found = set()
        before, new = self.gaps, {}
        for text, hits in self._scanned([t for t in keys if keys[t] not in self.answers]):
            new[keys[text]] = hits | self._asked([text], self.each)
        if self.gaps == before:  # else it is not all that is to be found: asked again
            self.answers.update(new)
        return out.union(*(new.get(k) or self.answers.get(k, ()) for k in keys.values()))

    def in_path(self, path: str) -> Found:
        """The names, private repositories and credentials that the words of a path hold."""
        words = _spellings(path)
        spelled = re.sub(r"[\W_]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", path))
        held = {
            self._found("registry", term)
            for term, name in self.names.items()
            if any(map(_is_in, name, words))
        }
        secrets_only = [d for d in self.in_paths if d is credential]
        held |= self._asked([_touched(path)], secrets_only)
        return held | self._asked([spelled], self.in_paths)

    def shown(self, path: str, names: Iterable[tuple[str, str]] = ()) -> str:
        """``path`` as it may be reported: an id when it holds a finding, or a part of one of
        the ``names`` found in its file, or when a scanner found something there and could
        not be asked about the path alone; and when it holds what may be a key."""
        names = set(names)
        before, spellings = self.gaps, _spellings(path)

        def tells(category: str, term: str) -> bool:
            if category == "credential":  # the term is a scanner's rule
                return self.gaps > before
            for name, words in zip(_spellings(term), spellings):
                name = [w for w in name if not w.isdigit()]
                joined = "".join(w for w in words if not w.isdigit())
                if name and all(w in joined for w in name):
                    return True
                if category == "registry" and any(
                    (len(w) > 2 and w in words) or (len(w) > 3 and w in joined)
                    for w in name
                ):
                    return True
            return False

        if (
            OPAQUE.search(path)
            or self([path])
            or self.in_path(path)
            or any(tells(category, term) for category, term in names)
        ):
            return f"(name withheld, {self.id_of(path)})"
        return path


def _remote_refs(git: Git, url: str) -> str | None:
    """A digest of what GitHub serves of the history; ``None`` when it does not answer."""
    listed = git("ls-remote", url)
    if listed is None:
        return None
    lines = listed.decode("utf-8", "replace").splitlines()
    return text_hash(*sorted(x for x in lines if not TRIAL_MERGES.search(x)))


def _clone(url: str, folder: Path, *, git: Git, reference=None) -> Git | None:
    """A bare clone of all that is public, pull requests' commits and notes too."""
    borrow = []
    if reference:  # of a linked worktree, the repository it belongs to
        shared = Git(reference, git.end, alone=True).text(
            "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
        borrow = ["--reference-if-able", shared.strip() or str(reference)]
    if git("clone", "-q", "--bare", *borrow, url, str(folder)) is None:
        return None
    clone = Git(folder, git.end, seconds=git.seconds, alone=True)
    whole = clone("fetch", "-q", url, *ALL_REFS) is not None
    if reference:  # one that lacks objects itself (a partial clone) is no help
        whole = whole and clone("rev-list", "--objects", "--all", "--quiet") is not None
        if not whole:
            return _clone(url, folder.with_name("again"), git=git)
    return clone if whole else None


def _recorded(texts: Iterable, reading: _Reading, find: _Finder) -> Iterator:
    """``texts``, once what the words of their paths hold is recorded."""
    known: dict[str, Found] = {}
    for place, text in texts:
        path = place.partition(" ")[2]
        if path not in known:
            known[path] = find.in_path(path)
        reading.add(place, known[path])
        yield place, text


def _read_repository(git: Git, reading: _Reading, find: _Finder, *, end: float) -> None:
    """Read the names of the refs, the current files, then the whole history."""
    # newest first, as git log gives the commits: the last one seen is the oldest
    listed = git(
        "for-each-ref", "--sort=-creatordate", "--format=%(objectname) %(refname)"
    )
    if listed is None:
        raise RuntimeError("the refs could not be listed")
    refs = [x.split(" ", 1) for x in listed.decode("utf-8", "replace").split("\n") if x]
    for tip, name in refs:
        if not name.startswith("refs/pull/"):  # GitHub's own names
            name = re.sub(r"^refs/(heads|tags)/", "", name)
            reading.add(f"{tip[:8]} {REF_NAME}", find([name]) | find.in_path(name))
    tips = list(dict.fromkeys(tip for tip, _ in refs))
    if not tips:  # an empty repository
        return
    unlisted: list[str] = []
    before = find.gaps
    with git.objects() as read:
        files = tree_texts(HEAD, HEAD, git=git, read=read, gap=unlisted.append)
        for place, found in judged(_recorded(files, reading, find), find, end=end):
            reading.add(place, found)
    for text in unlisted:
        reading.cut(text)
    reading.knows_current = not unlisted and find.gaps == before
    history = published_texts(
        tips, [], git=git, note=reading.note, gap=reading.cut, renames=False
    )
    for place, found in judged(_recorded(history, reading, find), find, end=end):
        reading.add(place, found)


def _read_package(
    git: Git,
    reading: _Reading,
    find: _Finder,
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
    if not sdist.PROJECT_NAME.fullmatch(name):
        reading.note("the repository's name for its package is not one PyPI accepts")
        return
    about["name"] = find.shown(name)
    if about["name"] != name:
        reading.cut("PyPI was not asked about a name that is withheld")
        return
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

    for place, found in judged(_recorded(texts(), reading, find), find, end=end):
        reading.add(place, found)


def _package_line(about: dict, reading: _Reading, shown: Callable) -> dict:
    """The report's ``package``: what is found at each path, a package has no commits."""
    report = reading.report(shown)
    found = {
        category: {path: sorted(entries) for path, entries in paths.items()}
        for category, paths in report["found"].items()
    }
    return {**about, "unread": list(reading.unread), **report, "found": found}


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
    key, end = machine_key(), time.monotonic() + seconds
    reading, line = _Reading(), {"status": "failed", "refs": None}
    url = url_of(repo)
    with (
        tempfile.TemporaryDirectory(
            prefix="pubcheck-", ignore_cleanup_errors=True
        ) as tmp,
        _guarded(reading, "the repository", seconds=seconds),
    ):
        git = Git(tmp, end, seconds=seconds, alone=True)
        if (refs := _remote_refs(git, url)) is None:
            reading.cut("GitHub did not answer for this repository")
        elif before := kept(refs):
            return before
        elif (
            clone := _clone(url, Path(tmp) / "r", git=git, reference=reference)
        ) is None:
            reading.cut("the repository could not be cloned")
        else:
            id_of = lambda text: hmac.digest(
                key, text.encode("utf-8", "surrogatepass"), "sha256"
            ).hex()[:8]
            find = _Finder(
                repo,
                vocab=vocab,
                detectors=detectors,
                own=own_names(repo, git=git),
                end=end,
                reading=reading,
                id_of=id_of,
            )
            about, packed = {}, _Reading()
            if package:  # first: it is small, and a history may take all the time
                with _guarded(packed, "the package", seconds=seconds):
                    ask = partial(fetch, end=end)
                    _read_package(clone, packed, find, end=end, fetch=ask, about=about)
            with _guarded(reading, "the repository", seconds=seconds):
                _read_repository(clone, reading, find, end=end)
            find.end = time.monotonic() + ASK_SECONDS  # to check the paths themselves
            find([path for part in (reading, packed) for _, path, _ in part.commits])
            line = {"status": "partial", "refs": refs, **reading.report(find.shown)}
            if package:
                line["package"] = _package_line(about, packed, find.shown)
            # last: what could not be checked of a path counts too
            line["status"] = "whole" if reading.whole and packed.whole else "partial"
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
    return _state_dir() / "history.jsonl"


def _rules(detectors: Iterable) -> str:
    """A digest of what a sweep reads with: this version, the settings, the detectors."""
    try:
        release = version("pubcheck")
    except PackageNotFoundError:
        release = ""
    conf = json.dumps(settings(), sort_keys=True, default=str)
    return text_hash(release, conf, *(d.__name__ for d in detectors))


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


def _still_good(
    line: Mapping, refs: str, *, names: str, rules: str, package: bool, after: float
) -> bool:
    """Whether a kept line answers what is asked now."""
    return (
        line.get("status") == "whole"
        and line.get("refs") == refs
        and line.get("names") == names
        and line.get("rules") == rules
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
    machine_key()  # no key, no sweep: said before anything is cloned
    rules = _rules(options.get("detectors", HISTORY_DETECTORS))
    for repo, reference in dict(targets).items():
        before = lines.get(repo.lower(), {})
        good = partial(
            _still_good,
            before,
            names=names,
            rules=rules,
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
            now = int(time.time())
            line = {"repo": repo, "names": names, "rules": rules, "swept_at": now, **line}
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
