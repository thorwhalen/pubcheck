"""Check what a ``git push`` publishes, from git's own ``pre-push`` hook.

The other surfaces check what an agent or a connector posts. This one also covers commits
made by hand, in an editor or a terminal, because git itself runs it. Install it by calling
the command from a ``pre-push`` hook (one repository's, or a global ``core.hooksPath``)::

    public-text-guard pre-push "$1" "$2"    # git gives the refs on stdin
    [ $? -eq 10 ] && exit 1                 # only a finding stops the push

For a GitHub target not known to be private it reads, for each commit the remote does not
have yet, its message, the names of the files it touches and the lines it adds (a line added
and removed again is still published history; a merge's own lines count), and the messages of
annotated tags. It looks for :data:`PUSH_DETECTORS`: names from the registry, a description of
a person, a credential.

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
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field

from pubcheck.base import Budget
from pubcheck.detectors import PROFILE_WINDOW, credential, person_profile, registry
from pubcheck.sources import cached_visibility, lookup_visibility, parse_slug

#: What stops a push. Code says more than prose does, so the prose rules do not run here.
PUSH_DETECTORS = (registry, person_profile, credential)
#: The exit code of a finding: no shell, shim or Python error uses it.
FOUND = 10
#: Set to any value for one push, to publish despite the findings.
OVERRIDE_ENV = "PUBCHECK_PUSH_OK"
#: Seconds the whole check may take, and of those, the question "is it private?".
PUSH_SECONDS = 30.0
VISIBILITY_SECONDS = 4.0
#: The most characters read of one text, and of a whole push.
TEXT_CHARS = 5_000_000
PUSH_CHARS = 40_000_000
PIECE = 50_000
#: Characters given to one check: a check per text would make a large push slow.
BATCH_CHARS = 400_000
#: Files read even when git calls them binary (a ``-diff`` attribute, UTF-16, a NUL).
TEXT_FILES = re.compile(
    r"\.(?:ipynb|md|txt|rst|csv|tsv|jsonl?|ya?ml|toml|html?|xml|py|js|ts|tsx|sql|log)$",
    re.I,
)
MESSAGE = "(commit message)"
_NONE = re.compile(r"^0+$")
_COMMIT = "\x01"
_HUNK = re.compile(r"^(@@+) ")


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


def github_repo(url: str, *, ssh_hostname: Callable = _ssh_hostname) -> str | None:
    """``owner/repo`` when ``url`` pushes to GitHub, by any of its addresses or an ssh alias.

    >>> alias = {"gh-work": "github.com"}.get
    >>> [github_repo(u, ssh_hostname=alias) for u in ("git@github.com:octo/app.git",
    ...     "https://www.github.com/octo/app", "ssh://git@ssh.github.com:443/octo/app.git",
    ...     "gh-work:octo/app", "git@example.org:octo/app", "../app.git", "/srv/app.git")]
    ['octo/app', 'octo/app', 'octo/app', 'octo/app', None, None, None]
    """
    if found := re.match(
        r"^([a-z][a-z0-9+.-]*)://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)$", url, re.I
    ):
        scheme, host, path = found.groups()
        by_ssh = scheme.lower() in ("ssh", "git+ssh")
    elif found := re.match(
        r"^(?:[^@/:]+@)?([^/:]{2,}):(?!/)(.+)$", url
    ):  # C:\x is a drive
        (host, path), by_ssh = found.groups(), True
    else:
        return None
    host = host.lower()
    names = {"github.com", "www.github.com", "ssh.github.com"}
    if host not in names and by_ssh:
        host = ssh_hostname(host) or host
    return parse_slug(f"https://github.com/{path}") if host in names else None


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


class _Git:
    """git in one checkout, until a moment: bytes in, text out, no newline translated."""

    def __init__(self, repo_dir, end: float):
        self.repo_dir, self.end = repo_dir, end

    def _args(self, args):
        return ["git", "-c", "core.quotepath=off", *args]

    def __call__(self, *args) -> str | None:
        """What git prints, or ``None`` when it fails."""
        done = subprocess.run(
            self._args(args),
            capture_output=True,
            cwd=self.repo_dir,
            timeout=max(self.end - time.monotonic(), 0.1),
        )
        return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None

    def lines(self, *args, given: str = "") -> Iterator[str]:
        """git's output line by line, as it comes; ``RuntimeError`` when git fails."""
        with tempfile.TemporaryFile() as stdin:
            stdin.write(given.encode())
            stdin.seek(0)
            process = subprocess.Popen(
                self._args(args),
                stdin=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=self.repo_dir,
            )
        try:
            for line in process.stdout:
                if time.monotonic() > self.end:
                    raise TimeoutError
                yield line.removesuffix(b"\n").decode("utf-8", "replace")
            if process.wait() != 0:
                raise RuntimeError("git log failed")
        finally:
            process.stdout.close()
            process.kill()
            process.wait()


def _blob(git: _Git, commit: str, path: str) -> str | None:
    """A file git calls binary, read as text: UTF-16 when it says so, else UTF-8."""
    done = subprocess.run(
        git._args(["cat-file", "blob", f"{commit}:{path}"]),
        capture_output=True,
        cwd=git.repo_dir,
        timeout=max(git.end - time.monotonic(), 0.1),
    )
    if done.returncode != 0:
        return None
    utf16 = done.stdout[:2] in (b"\xff\xfe", b"\xfe\xff")
    return done.stdout[: 2 * TEXT_CHARS].decode("utf-16" if utf16 else "utf-8", "replace")


def _remotes_of(repo: str, remote: str, *, git: _Git) -> list[str]:
    """The remotes that are ``repo``: what they have is published there already.

    A push to an address has no remote of its own. Another remote's commits do not count: a
    private repository's history pushed to a public one is news there.
    """
    names = [n for n in (git("remote") or "").split("\n") if n]
    if remote in names:
        return [remote]
    return [
        n
        for n in names
        if github_repo((git("remote", "get-url", n) or "").strip()) == repo
    ]


def published_texts(
    refs: Iterable[str], remotes: Iterable[str], *, git: _Git
) -> Iterator[tuple[str, str]]:
    """``(place, text)`` for all a push publishes: tag and commit messages, and for each file
    a commit touches, its name and the lines added to it.
    """
    tips, known = pushed_tips(refs)
    for tip in tips:
        if (git("cat-file", "-t", tip) or "").strip() == "tag":
            yield f"{tip[:8]} (tag message)", git("cat-file", "tag", tip) or ""
    # the remote's tip may be a commit this checkout never fetched
    known = [k for k in known if git("cat-file", "-e", f"{k}^{{commit}}") is not None]
    revisions = [*tips, *(f"^{k}" for k in known)]
    log = git.lines(
        *("log", f"--format={_COMMIT}%H%n%B", "-p", "--unified=0", "--no-color", "-M"),
        *("--no-ext-diff", "--no-textconv", "--diff-merges=dense-combined"),
        *("--stdin", "--not", *(f"--remotes={name}" for name in remotes)),
        given="\n".join(revisions) + "\n",
    )
    commit, place, path, text, size, parents = "", None, None, [], 0, 0

    def done():
        return [(place, "\n".join(text))] if place and text else []

    for line in log:
        if re.match(rf"^{_COMMIT}[0-9a-f]{{40,64}}$", line):
            yield from done()
            commit, path, parents = line[1:], None, 0
            place, text, size = f"{commit[:8]} {MESSAGE}", [], 0
        elif line.startswith(("diff --git ", "diff --cc ", "diff --combined ")):
            yield from done()
            place, path, text, size, parents = None, None, [], 0, 0
        elif place and place.endswith(MESSAGE):
            text.append(line)
        elif hunk := _HUNK.match(line):
            parents = len(hunk.group(1)) - 1
        elif not parents and line.startswith(("+++ ", "rename to ")):
            path = (
                line.removeprefix("+++ ")
                .removeprefix("rename to ")
                .rstrip("\t")
                .strip('"')
            )
            path = path.removeprefix("b/")
            if path != "/dev/null":
                place, text = f"{commit[:8]} {path}", [path]
        elif not parents and line.startswith("Binary files "):
            path = (
                line.removesuffix(" differ")
                .rpartition(" and ")[2]
                .strip('"')
                .removeprefix("b/")
            )
            if path != "/dev/null":
                place, text = f"{commit[:8]} {path}", [path]
                if TEXT_FILES.search(path):
                    text.append(_blob(git, commit, path) or "")
        elif parents and "+" in line[:parents] and "-" not in line[:parents]:
            size += len(line)
            if size <= TEXT_CHARS or len(text) == 1:
                text.append(line[parents:])
    yield from done()


def own_names(repo: str, *, git) -> frozenset[str]:
    """The writer's own names, no news to anybody: the repository's owner, git's ``user.name``."""
    full = (git("config", "user.name") or "").strip()
    return frozenset(n.lower() for n in (repo.split("/")[0], full, *full.split()) if n)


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
    refs = list(refs)
    repo = github_repo(url) if pushed_tips(refs)[0] else None
    if repo is None:  # nothing pushed, or not to GitHub: a local path, another host
        return report
    cache = cached_visibility() if visibility is None else visibility
    budget = Budget(min(seconds, VISIBILITY_SECONDS))
    private = lookup_visibility(repo, cache, budget=budget, remote=url)
    if private is True:
        return report
    report.confirmed_public = private is False
    end = time.monotonic() + seconds
    git = _Git(repo_dir, end)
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

    def judge(batch) -> None:
        """One check for the batch; then a check per text, to say where, while time allows."""
        if not batch:
            return
        if time.monotonic() > end:
            raise TimeoutError
        if not (whole := ask([text for _, text in batch])):
            return
        for place, text in batch:
            if time.monotonic() > end:
                report.findings.append(("(somewhere in this push)", tuple(sorted(whole))))
                raise TimeoutError
            if found := ask([text]):
                report.findings.append((place, tuple(sorted(found))))

    batch, size, total = [], 0, 0
    try:
        try:
            for place, text in published_texts(
                refs, _remotes_of(repo, remote, git=git), git=git
            ):
                if total + len(text) > max_chars:
                    report.note(f"{place} was not read: the push is too large")
                    continue
                total += len(text)
                for piece in pieces(text):
                    batch.append((place, piece))
                    size += len(piece)
                    if size > BATCH_CHARS:
                        full, batch, size = batch, [], 0
                        judge(full)
        finally:
            judge(batch)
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
