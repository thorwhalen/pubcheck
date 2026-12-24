"""Check what a ``git push`` publishes, from git's own ``pre-push`` hook.

The other surfaces check what an agent or a connector posts. This one also covers commits
made by hand, in an editor or a terminal, because git itself runs it. Install it by calling
the command from a ``pre-push`` hook (one repository's, or a global ``core.hooksPath``)::

    public-text-guard pre-push "$1" "$2"    # git gives the refs on stdin

For a public target it reads, for each commit the remote does not have yet, the lines the
commit adds and its message (a line added and removed again is still published history), and
looks for :data:`PUSH_DETECTORS`: names from the registry, a description of a person, a
credential. Files of any size are read, in overlapping pieces; binary files are not.

It stops a push only on a finding. A private target, an error, or a push too large to read
in time passes, and the last two say so: a hook that runs on every push must never be the
reason an ordinary one fails.

>>> pieces("abcdefgh", size=5, overlap=2)
['abcde', 'defgh']
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field

from pubcheck.base import Budget
from pubcheck.detectors import PROFILE_WINDOW, credential, person_profile, registry
from pubcheck.sources import cached_visibility, lookup_visibility, parse_slug

#: What stops a push. Code says more than prose does, so the prose rules do not run here.
PUSH_DETECTORS = (registry, person_profile, credential)
#: Set to any value for one push, to publish despite the findings.
OVERRIDE_ENV = "PUBCHECK_PUSH_OK"
#: Seconds the whole check may take, and the most characters it reads.
PUSH_SECONDS = 30.0
PUSH_CHARS = 20_000_000
PIECE = 50_000
#: Texts given to one check, so that a large push is not one check per file.
BATCH_CHARS = 1_000_000
MESSAGE = "(commit message)"
_NONE = re.compile(r"^0+$")


@dataclass
class PushReport:
    """What a push check found: ``findings`` as ``(place, categories)``, and what it did not read."""

    findings: list[tuple[str, list[str]]] = field(default_factory=list)
    unread: str | None = None


def pieces(text: str, *, size: int = PIECE, overlap: int = PROFILE_WINDOW) -> list[str]:
    """``text`` in pieces of ``size`` characters that overlap, so nothing is cut in two unseen."""
    step = size - overlap
    return [text[i : i + size] for i in range(0, max(len(text) - overlap, 1), step)]


def pushed_commits(refs: Iterable[str], remote: str, *, run) -> list[str]:
    """The commits of ``refs`` (git's ``pre-push`` lines) that ``remote`` does not have yet."""
    tips, known = [], []
    for line in refs:
        parts = line.split()
        if len(parts) != 4 or _NONE.match(parts[1]):  # a deleted branch publishes nothing
            continue
        tips.append(parts[1])
        if not _NONE.match(parts[3]):
            known.append(parts[3])
    if not tips:
        return []
    # the remote's tip may be a commit this checkout never fetched
    known = [k for k in known if run("cat-file", "-e", f"{k}^{{commit}}") is not None]
    out = run("rev-list", *tips, "--not", *known, f"--remotes={remote}")
    if out is None:
        raise RuntimeError("git rev-list failed")
    return out.split()


def added_by_commit(commit: str, *, run) -> Iterator[tuple[str, str]]:
    """``(place, text)`` for a commit: its message, and the lines it adds to each file."""
    out = run(
        *("show", "--format=%B%x00", "--unified=0", "--no-color", "--no-renames"),
        *("--no-ext-diff", "--no-textconv", "--diff-merges=off", commit),
    )
    if out is None:
        raise RuntimeError("git show failed")
    message, _, patch = out.partition("\0")
    short = commit[:8]
    yield f"{short} {MESSAGE}", message
    path, lines, in_hunk = None, [], False
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            if lines:
                yield f"{short} {path}", "\n".join(lines)
            path, lines, in_hunk = None, [], False
        elif line.startswith("@@"):
            in_hunk = True
        elif not in_hunk and line.startswith("+++ "):
            path = line[4:].strip().strip('"').removeprefix("b/")
        elif in_hunk and line.startswith("+"):
            lines.append(line[1:])
    if lines:
        yield f"{short} {path}", "\n".join(lines)


def own_names(repo: str, *, run) -> frozenset[str]:
    """The writer's own names, no news to anybody: the repository's owner, git's ``user.name``."""
    full = (run("config", "user.name") or "").strip()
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
    """Check what a push of ``refs`` to ``url`` publishes. ``visibility``: known answers."""
    if check is None:
        from pubcheck import check
    end = time.monotonic() + seconds
    repo = parse_slug(url)
    if repo is None:  # not GitHub: a local path or another host, not ours to judge
        return PushReport()
    cache = cached_visibility() if visibility is None else visibility
    if lookup_visibility(repo, cache, budget=Budget(seconds), remote=url) is True:
        return PushReport()

    def run(*args):
        done = subprocess.run(
            ["git", "-c", "core.quotepath=off", *args],
            capture_output=True,
            text=True,
            errors="replace",
            cwd=repo_dir,
            timeout=max(end - time.monotonic(), 0.1),
        )
        return done.stdout if done.returncode == 0 else None

    own = own_names(repo, run=run)

    def ask(texts):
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
        return {
            category
            for category, term in verdict.findings
            if not (category == "registry" and term.lower() in own)
        }

    report = PushReport()

    def judge(batch):
        """One check for the batch; a check per text only to say where."""
        if batch and ask([text for _, text in batch]):
            for place, text in batch:
                if found := ask([text]):
                    report.findings.append((place, sorted(found)))

    batch, size, total = [], 0, 0
    try:
        for commit in pushed_commits(refs, remote, run=run):
            for place, text in added_by_commit(commit, run=run):
                total += len(text)
                if total > max_chars or time.monotonic() > end:
                    raise TimeoutError
                for piece in pieces(text):
                    batch.append((place, piece))
                    size += len(piece)
                    if size > BATCH_CHARS:
                        judge(batch)
                        batch, size = [], 0
    except (TimeoutError, subprocess.TimeoutExpired):
        report.unread = (
            "the push is too large to read in time; only its newest commits were checked"
        )
    judge(batch)
    report.findings = list(dict.fromkeys((p, tuple(c)) for p, c in report.findings))
    return report


def main(remote: str, url: str, *, refs=None, out=None, **kwargs) -> int:
    """The hook: 1 stops the push (a finding), 0 lets it go. Says why on ``out`` (stderr)."""
    out = out or sys.stderr
    say = lambda text: print(f"[public-text-guard] {text}", file=out)
    if os.environ.get(OVERRIDE_ENV):
        say(f"not checked: {OVERRIDE_ENV} is set")
        return 0
    try:
        lines = list(sys.stdin if refs is None else refs)
        report = check_push(lines, remote=remote, url=url, **kwargs)
    except Exception as error:  # the type only: a message can echo the text
        say(f"this push was not checked ({type(error).__name__})")
        return 0
    if report.unread:
        say(report.unread)
    if not report.findings:
        return 0
    say("push stopped: the repository is public, and these commits add")
    for place, categories in report.findings:
        say(f"  {place}: {', '.join(categories)}")
    say(
        "Take it out of the commits themselves (a later commit that removes it still publishes "
        f"it), or, if it is meant to be public: {OVERRIDE_ENV}=1 git push"
    )
    return 1
