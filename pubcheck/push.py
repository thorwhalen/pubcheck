"""Check what a ``git push`` publishes, from git's own ``pre-push`` hook.

The other surfaces check what an agent or a connector posts. This one also covers commits
made by hand, in an editor or a terminal, because git itself runs it. Install it by calling
the command from a ``pre-push`` hook (one repository's, or a global ``core.hooksPath``)::

    public-text-guard pre-push "$1" "$2"    # git gives the refs on stdin
    [ $? -eq 10 ] && exit 1                 # only a finding stops the push

For a GitHub target not known to be private it reads what the target does not have yet: each
commit's message, the names of the files it adds or changes, the lines it adds to them (a line
added and removed again is still published history; in a merge, the lines no parent has), and
the messages of annotated tags. Files are read by their content, not from git's diff text, so
no attribute, quoting or encoding hides a line. It looks for :data:`PUSH_DETECTORS`: names from
the registry, a description of a person, a credential.

The exit code is :data:`FOUND` on a finding and only then, so that a hook can tell it from a
command that is missing, old or broken. Whatever could not be checked is said and does not
stop the push: a hook that runs on every push must never be the reason an ordinary one fails.
A finding made before something went wrong still counts.

>>> pieces("abcdefgh", size=5, overlap=2)
['abcde', 'defgh']
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from functools import lru_cache

from pubcheck.base import Budget
from pubcheck.detectors import PROFILE_WINDOW, credential, person_profile, registry
from pubcheck.sources import cached_visibility, lookup_visibility, parse_slug

#: What stops a push. Code says more than prose does, so the prose rules do not run here.
PUSH_DETECTORS = (registry, person_profile, credential)
#: The exit code of a finding: no shell, shim or Python error uses it.
FOUND = 10
#: Set to any value for one push, to publish despite the findings.
OVERRIDE_ENV = "PUBCHECK_PUSH_OK"
#: Seconds the whole check may take, and of those, each question to GitHub.
PUSH_SECONDS = 30.0
VISIBILITY_SECONDS = 4.0
REFS_SECONDS = 8.0
#: The most characters read of a whole push.
PUSH_CHARS = 40_000_000
PIECE = 50_000
#: Characters given to one check: a check per text would make a large push slow.
BATCH_CHARS = 400_000
MESSAGE = "(commit message)"
MISSING = "some files were not read: git does not have them here"
_NONE = re.compile(r"^0+$")
_LINE = re.compile(r"\r\n|\r|\n")
GITHUB = {"github.com", "www.github.com", "ssh.github.com"}
GIST = "gist.github.com"


@dataclass
class PushReport:
    """What a push check found: ``findings`` as ``(place, categories)``, and what it did not read."""

    findings: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    confirmed_public: bool = True

    def note(self, text: str) -> None:
        """Say once that something was not checked."""
        if text not in self.unread:
            self.unread.append(text)


def pieces(text: str, *, size: int = PIECE, overlap: int = PROFILE_WINDOW) -> list[str]:
    """``text`` in pieces of ``size`` characters that overlap, so nothing is cut in two unseen."""
    step = size - overlap
    return [text[i : i + size] for i in range(0, max(len(text) - overlap, 1), step)]


def _ssh_hostname(host: str) -> str | None:
    """The host an ssh alias stands for (``ssh -G`` reads the config and connects to nothing)."""
    try:
        done = subprocess.run(
            ["ssh", "-G", host], capture_output=True, text=True, timeout=3
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"(?m)^hostname (\S+)$", done.stdout)
    return found.group(1).lower() if found else None


def github_repo(
    url: str, *, ssh_hostname: Callable = _ssh_hostname, note=None
) -> str | None:
    """``owner/repo`` when ``url`` pushes to GitHub, by any of its addresses or an ssh alias;
    ``gist.github.com/ID`` for a gist. ``note`` is told of an ssh host that nothing resolves.

    >>> alias = {"gh-work": "github.com"}.get
    >>> [github_repo(u, ssh_hostname=alias) for u in ("git@github.com:octo/app.git",
    ...     "https://www.github.com/octo/app", "ssh://git@ssh.github.com:443/octo/app.git",
    ...     "gh-work:octo/app", "git@github.com:/octo/app.git")] == ["octo/app"] * 5
    True
    >>> [github_repo(u, ssh_hostname=alias) for u in ("git@gist.github.com:0a1b.git",
    ...     "git@example.org:octo/app", "../app.git", "/srv/app.git", "C:/app")]
    ['gist.github.com/0a1b', None, None, None, None]
    """
    if found := re.match(
        r"^([a-z][a-z0-9+.-]*)://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)$", url, re.I
    ):
        scheme, host, path = found.groups()
        by_ssh = "ssh" in scheme.lower()
    elif found := re.match(
        r"^(?:[^@/:]+@)?([^/:]{2,}):(.+)$", url
    ):  # one letter is a drive
        (host, path), by_ssh = found.groups(), True
    else:
        return None
    host, path = host.lower(), path.strip("/")
    if by_ssh and host not in GITHUB | {GIST}:
        real = ssh_hostname(host)
        if real is None and note:
            note("not checked: the ssh host of this remote could not be resolved")
        host = real or host
    if host == GIST:
        return f"{GIST}/{path.removesuffix('.git').rpartition('/')[2]}"
    return parse_slug(f"https://github.com/{path}") if host in GITHUB else None


def pushed_tips(refs: Iterable[str]) -> tuple[list[str], list[str]]:
    """``(pushed, already there)`` object names of git's ``pre-push`` lines."""
    tips, known = [], []
    for line in refs:
        parts = line.split()
        if len(parts) != 4 or _NONE.match(parts[1]):  # a deleted branch publishes nothing
            continue
        tips.append(parts[1])
        if not _NONE.match(parts[3]):
            known.append(parts[3])
    return tips, known


@lru_cache(maxsize=1)
def _places_in_environment() -> tuple[str, ...]:
    """The variables that tell git which repository to use, wherever it runs."""
    asked = ["git", "rev-parse", "--local-env-vars"]
    names = subprocess.run(asked, capture_output=True, text=True).stdout.split()
    return tuple(name for name in names if not name.startswith("GIT_CONFIG"))


class Git:
    """git in one checkout, until a moment: then what runs is stopped, ``TimeoutError``.

    ``alone``: in ``repo_dir`` whatever repository the environment names, as it does in a
    hook or an alias of git's.
    """

    def __init__(
        self,
        repo_dir,
        end: float,
        *,
        seconds: float = PUSH_SECONDS,
        alone: bool = False,
    ):
        self.repo_dir, self.end, self.seconds = repo_dir, end, seconds
        # ask nobody: git push itself has just asked what there was to ask
        quiet = {
            "GIT_TERMINAL_PROMPT": "0",
            "SSH_ASKPASS": "false",
            "SSH_ASKPASS_REQUIRE": "force",
        }
        self.env = {**os.environ, **quiet}
        for name in _places_in_environment() if alone else ():
            self.env.pop(name, None)

    def __call__(
        self, *args, given: str = "", seconds: float | None = None
    ) -> bytes | None:
        """What git prints, or ``None`` when it fails; ``seconds`` bounds this one command."""
        left = self.end - time.monotonic()
        if left <= 0:
            raise TimeoutError
        done = subprocess.run(
            ["git", "-c", "core.quotepath=off", *args],
            input=given.encode(),
            capture_output=True,
            cwd=self.repo_dir,
            timeout=min(left, self.seconds if seconds is None else seconds),
            env=self.env,
        )
        return done.stdout if done.returncode == 0 else None

    def text(self, *args, **kwargs) -> str:
        """What git prints, as text; empty when it fails."""
        return (self(*args, **kwargs) or b"").decode("utf-8", "replace")

    @contextmanager
    def objects(self) -> Iterator[Callable]:
        """A function that gives ``(type, content)`` of an object, from one running git."""
        process = subprocess.Popen(
            ["git", "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=self.repo_dir,
            env=self.env,
        )
        alarm = threading.Timer(max(self.end - time.monotonic(), 0), process.kill)
        alarm.start()

        def read(name: str) -> tuple[str, bytes]:
            try:
                process.stdin.write(name.encode() + b"\n")
                process.stdin.flush()
            except OSError:
                raise TimeoutError from None
            head = process.stdout.readline().split()
            if not head:
                raise TimeoutError
            if len(head) != 3:
                return "missing", b""
            content = process.stdout.read(int(head[2]) + 1)
            if len(content) <= int(head[2]):
                raise TimeoutError
            return head[1].decode(), content[:-1]

        try:
            yield read
        finally:
            alarm.cancel()
            process.kill()
            process.wait()
            process.stdout.close()
            with suppress(OSError):
                process.stdin.close()


def as_text(content: bytes) -> str | None:
    """A file's content as text, whatever git calls it; ``None`` for a picture, an archive.

    >>> as_text(b"a\\0b token"), as_text("a".encode("utf-16")), as_text(bytes(range(32)) * 9)
    ('a\\x00b token', 'a', None)
    """
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16", "replace")
    head = content[:8000]
    control = sum(byte < 32 and byte not in b"\t\n\r\f\x1b" for byte in head)
    if control > len(head) * 0.3:
        return None
    text = content.decode("utf-8", "replace")
    return None if text[:8000].count("\ufffd") > len(head) * 0.1 else text


def _changes(raw: bytes) -> Iterator[tuple[str, str, list[str], str]]:
    """``(commit, path, the file before in each parent, the file now)`` from ``git log --raw -z``."""
    commit, tokens = "", iter(raw.decode("utf-8", "replace").split("\0"))
    for token in tokens:
        token = token.strip("\n")
        if found := re.match(r"\x01([0-9a-f]+)\s*", token):
            commit, token = found.group(1), token[found.end() :]
        if not token.startswith(":"):
            continue
        parents = len(token) - len(token.lstrip(":"))
        parts = token[parents:].split(" ")
        modes, names, status = parts[: parents + 1], parts[parents + 1 : -1], parts[-1]
        path = next(tokens)
        if parents == 1 and status[0] in "RC":
            path = next(tokens)
        if modes[-1] not in ("000000", "160000"):  # deleted; a submodule's commit
            yield commit, path, names[:-1], names[-1]


def _already_there(
    repo: str, remote: str, url: str, *, git: Git, note: Callable
) -> list[str]:
    """The commits the target has, by what it says itself.

    A branch of the target may have moved on since the last fetch. Its new tip is fetched (its
    objects only, no ref changes): with an unknown tip, all that was published long ago would
    look new. The tracking refs of a remote are not proof: its address may have changed since,
    from a private repository to this one. They count only when the target does not answer, and
    only for a remote that both fetches from and pushes to it.
    """

    def ask(*args) -> str | None:
        try:
            answer = git(*args, seconds=REFS_SECONDS)
        except subprocess.TimeoutExpired:
            return None
        return None if answer is None else answer.decode("utf-8", "replace")

    def missing(names: list[str]) -> list[str]:
        checked = git.text("cat-file", "--batch-check", given="\n".join(names) + "\n")
        return [
            line.split()[0] for line in checked.splitlines() if line.endswith(" missing")
        ]

    listed = ask("ls-remote", url)
    there = [line.split("\t") for line in (listed or "").splitlines() if "\t" in line]
    names = [name for name, _ in there]
    tips = list(dict.fromkeys(n for n, ref in there if ref.startswith("refs/heads/")))
    if listed is not None:
        unknown = missing(tips) if tips else []
        quiet = (
            "fetch",
            "-q",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-auto-maintenance",
        )
        if (
            not unknown
            or ask(*quiet, "--no-recurse-submodules", url, *unknown) is not None
        ):
            return names
    note("what the repository has already is not all known: some of this may be old")
    addresses = [
        git.text("remote", "get-url", *push, remote).strip() for push in ([], ["--push"])
    ]
    if any((github_repo(a) or "").lower() != repo.lower() for a in addresses):
        return names
    form = "--format=%(objectname)"
    return names + git.text("for-each-ref", form, f"refs/remotes/{remote}").split()


def spelled_out(path: str) -> str:
    """The words of a path, as a name in it would be written in a text.

    >>> spelled_out("notes/ada_lovelace-AdaLovelace.txt")
    'notes ada lovelace Ada Lovelace txt'
    """
    return re.sub(r"[\W_]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", path)).strip()


def file_text(path: str, lines: str) -> str:
    """What is checked of a file: its name, the words in it, and ``lines``."""
    return f"{path}\n{spelled_out(path)}\n{lines}"


def tree_texts(
    tree: str, place: str, *, git: Git, read: Callable, gap: Callable
) -> Iterator[tuple[str, str]]:
    """``(place and path, text)`` of each file of ``tree``; ``gap`` is told what is not there."""
    listed = git("ls-tree", "-r", "-z", tree)
    if listed is None:
        gap("the files of a commit or a tag could not be listed")
        return
    for entry in filter(None, listed.split(b"\0")):
        about, _, path = entry.partition(b"\t")
        _, kind, name = about.decode().split()
        if kind != "blob":  # a submodule's commit
            continue
        found, content = read(name)
        if found != "blob":
            gap(MISSING)
        path = path.decode("utf-8", "replace")
        yield f"{place} {path}", file_text(path, as_text(content) or "")


def published_texts(
    tips: list[str],
    known: Iterable[str],
    *,
    git: Git,
    note: Callable = lambda text: None,
    gap: Callable | None = None,
    renames: bool = True,
) -> Iterator[tuple[str, str]]:
    """``(place, text)`` for all that ``tips`` add to the ``known`` commits: messages, and for
    each file a commit touches, its name and the lines it had in no parent. With ``renames``
    a file that only moved adds nothing; without, all its lines are added at the new place.
    ``gap`` is told of what should have been read and was not (default: ``note``).
    """
    gap = gap or note
    with git.objects() as read:
        commits, loose, seen = [], [], set()
        for tip in tips:
            name = tip
            while (found := read(name))[0] == "tag" and name not in seen:
                seen.add(name)
                message = found[1].partition(b"\n\n")[2]  # after who made it, and when
                yield f"{tip[:8]} (tag message)", message.decode("utf-8", "replace")
                name = found[1].split(b"\n", 1)[0].removeprefix(b"object ").decode()
            if found[0] in ("missing", "tree", "blob"):
                loose.append((name, *found))
            elif found[0] == "commit":
                commits.append((name, found[1]))
        for name, kind, content in loose:  # a tag on files, not on a commit
            if kind == "tree":
                yield from tree_texts(name, name[:8], git=git, read=read, gap=gap)
            elif kind == "missing" or (text := as_text(content)) is None:
                gap(MISSING) if kind == "missing" else note("a tagged file is binary")
            else:
                yield f"{name[:8]} (tagged file)", text
        if not commits:
            return
        # the target may have commits this checkout never fetched
        have = [k for k in dict.fromkeys(known) if read(k)[0] in ("commit", "tag")]
        revisions = (
            "\n".join([*(name for name, _ in commits), *(f"^{k}" for k in have)]) + "\n"
        )
        messages = git("log", "-z", "--format=%H%n%B", "--stdin", given=revisions)
        changes = git(
            *(
                "-c",
                "log.showRoot=true",
                "log",
                "-z",
                "--format=%x01%H",
                "--raw",
                "--no-abbrev",
            ),
            *("-c", "-M" if renames else "--no-renames", "--stdin"),
            given=revisions,
        )
        if messages is None or changes is None:
            raise RuntimeError("git log failed")
        for message in filter(None, messages.decode("utf-8", "replace").split("\0")):
            commit, _, body = message.partition("\n")
            yield f"{commit[:8]} {MESSAGE}", body
        pictures = 0
        for commit, path, before, now in _changes(changes):
            place = f"{commit[:8]} {path}"
            kind, content = read(now)
            if kind != "blob":
                gap(MISSING)
            text = as_text(content)
            if text is None:
                pictures += 1
                yield place, file_text(path, "")
                continue
            olds = (as_text(read(old)[1]) for old in before if not _NONE.match(old))
            had = {line for old in olds if old for line in _LINE.split(old)}
            added = "\n".join(x for x in _LINE.split(text) if x not in had)
            yield place, file_text(path, added)
        if pictures:
            note(f"{pictures} binary file(s) checked by name only")


def judged(
    texts: Iterable[tuple[str, str]], ask: Callable[[list[str]], set], *, end: float
) -> Iterator[tuple[str | None, set]]:
    """``(place, found)`` for each of ``texts``, ``(place, text)``, where ``ask`` finds something.

    ``ask`` is asked once for a batch of texts, then text by text to say where, until the
    moment ``end``: then a batch known to hold something comes back once, its place ``None``,
    and ``TimeoutError`` is raised. When reading ``texts`` fails, what was read is judged first.

    >>> said = judged([("a", "x"), ("b", "BAD")], lambda ts: {t for t in ts if t == "BAD"},
    ...     end=time.monotonic() + 9)
    >>> list(said)
    [('b', {'BAD'})]
    """

    def judge(batch):
        if not batch:
            return
        if time.monotonic() > end:
            raise TimeoutError
        if not (whole := ask([text for _, text in batch])):
            return
        for place, text in batch:
            if time.monotonic() > end:
                yield None, whole
                raise TimeoutError
            if found := ask([text]):
                yield place, found

    batch, size, failed = [], 0, None
    try:
        for place, text in texts:
            for piece in pieces(text):
                batch.append((place, piece))
                size += len(piece)
                if size > BATCH_CHARS:
                    full, batch, size = batch, [], 0
                    yield from judge(full)
    except Exception as error:
        failed = error
    yield from judge(batch)
    if failed:
        raise failed


def own_names(repo: str, *, git: Git) -> frozenset[str]:
    """The writer's own names, no news to anybody: the repository's owner, git's ``user.name``."""
    full = git.text("config", "user.name").strip()
    return frozenset(n.lower() for n in (repo.split("/")[0], full, *full.split()) if n)


def _is_private(
    repo: str, url: str, known: Mapping | None, seconds: float
) -> bool | None:
    """Whether ``repo`` is private: GitHub is asked each time (a repository made public today
    must not pass on yesterday's answer), and the shared cache speaks when it does not answer."""
    if known is not None and repo.lower() in known:
        return known[repo.lower()]
    remote = re.sub(r"//[^@/]*@", "//", url)  # a password in it is not for the cache
    asked = lookup_visibility(
        repo, {}, budget=Budget(min(seconds, VISIBILITY_SECONDS)), remote=remote
    )
    return cached_visibility().get(repo.lower()) if asked is None else asked


def check_push(
    refs: Iterable[str],
    *,
    remote: str,
    url: str,
    repo_dir=None,
    seconds: float = PUSH_SECONDS,
    max_chars: int = PUSH_CHARS,
    detectors=PUSH_DETECTORS,
    check=None,
    visibility: Mapping[str, bool] | None = None,
) -> PushReport:
    """Check what a push of ``refs`` to ``url`` publishes. ``visibility``: known answers.

    Never raises for what goes wrong on the way: it is noted, beside the findings so far.
    """
    if check is None:
        from pubcheck import check
    report = PushReport()
    tips, known = pushed_tips(refs)
    repo = github_repo(url, note=report.note) if tips else None
    if repo is None:  # nothing pushed, or not to GitHub: a local path, another host
        return report
    private = (
        None if repo.startswith(GIST) else _is_private(repo, url, visibility, seconds)
    )
    if private is True:
        return report
    report.confirmed_public = private is False
    end = time.monotonic() + seconds
    git = Git(repo_dir, end)
    own = own_names(repo, git=git)

    def ask(texts) -> set[str]:
        verdict = check(
            texts[0],
            more=texts[1:],
            repo=repo,
            public=True,
            detectors=detectors,
            surface="git push",
            writer="pre-push",
            budget=max(end - time.monotonic(), 0.1),
        )
        if verdict.decision == "unavailable":
            report.note(f"some of it could not be checked: {verdict.reason}")
        elif verdict.registry == "unavailable":
            report.note("names were not checked: the registry did not answer")
        return {
            category
            for category, term in verdict.findings
            if not (category == "registry" and term.lower() in own)
        }

    def added() -> Iterator[tuple[str, str]]:
        there = _already_there(repo, remote, url, git=git, note=report.note)
        total = 0
        for place, text in published_texts(
            tips, known + there, git=git, note=report.note
        ):
            if total + len(text) > max_chars:
                report.note(f"{place} was not read: the push is too large")
                continue
            total += len(text)
            yield place, text

    try:
        for place, found in judged(added(), ask, end=end):
            place = place or "(somewhere in this push)"
            report.findings.append((place, tuple(sorted(found))))
    except (TimeoutError, subprocess.TimeoutExpired):
        report.note(f"part of it was not read: {seconds:.0f} seconds were not enough")
    except Exception as error:  # the type only: a message can echo the text
        report.note(f"part of it was not read ({type(error).__name__})")
    report.findings = list(dict.fromkeys(report.findings))
    return report


def main(remote: str, url: str, *, refs=None, out=None, **kwargs) -> int:
    """The hook: :data:`FOUND` on a finding, else 0. Says why on ``out`` (stderr)."""
    out = out or sys.stderr
    say = lambda text: print(f"[public-text-guard] {text}", file=out)
    if os.environ.get(OVERRIDE_ENV):
        say(f"not checked: {OVERRIDE_ENV} is set")
        return 0
    if refs is None and sys.stdin.isatty():
        say("git's pre-push hook runs this and gives the pushed refs on stdin")
        return 0
    try:
        lines = list(sys.stdin if refs is None else refs)
        report = check_push(lines, remote=remote, url=url, **kwargs)
    except Exception as error:
        say(f"this push was not checked ({type(error).__name__})")
        return 0
    for note in report.unread:
        say(note)
    if not report.findings:
        return 0
    public = (
        "is public" if report.confirmed_public else "may be public (GitHub did not say)"
    )
    say(f"push stopped: the repository {public}, and these commits hold")
    for place, categories in report.findings:
        say(f"  {place}: {', '.join(categories)}")
    say(
        "Take it out of the commits themselves (a later commit that removes it still publishes "
        f"it), or, if it is meant to be public: {OVERRIDE_ENV}=1 git push"
    )
    return FOUND
