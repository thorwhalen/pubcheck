"""Check what a change adds: the added lines of each file, plus a PR body, one text at a time.

A pull request to a public repository is a set of files, and what it adds is what needs
checking. :func:`added_lines` reads the lines a diff adds, by file; :func:`check_diff`
passes each file's added lines (cut into chunks the check accepts) and the body through
:func:`pubcheck.check`, and returns one :class:`DiffFinding` per text that does not pass,
naming where and which categories, never the text itself.

>>> from pubcheck.diff import format_finding, DiffFinding
>>> format_finding(DiffFinding("a.py", "flag", ["credential"]))
'a.py: flag credential'
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from pubcheck.base import MAX_TEXT, Budget, log_event, settings
from pubcheck.sources import (
    cached_visibility,
    gh_repo_view,
    look_up_named,
    lookup_visibility,
    origin,
)

#: The place name of the PR body among the checked texts.
BODY = "(PR body)"
#: Characters per check; below ``MAX_TEXT`` (longer texts are held unchecked) with room for ``more``.
CHUNK = MAX_TEXT - 10_000
#: The most repositories one unattended change is looked up for, and the seconds it takes.
NAMED_LOOKUPS_IN_CHANGE = 20
NAMED_SECONDS_IN_CHANGE = 8.0
#: Stands for a binary file's content: it cannot be read, so it does not pass.
_DECORATOR = re.compile(r"^\s*@[\w.]+")
BINARY = "\0binary"


@dataclass
class DiffFinding:
    """One text of a change that did not pass: where, the decision and the categories."""

    where: str
    decision: str
    categories: list[str] = field(default_factory=list)
    reason: str | None = None

    @property
    def exit_code(self) -> int:
        """1 for a flag, 2 for anything that could not be checked."""
        return 1 if self.decision == "flag" else 2


def format_finding(finding: DiffFinding) -> str:
    """``path: decision categories``: the line a caller prints for one finding.

    >>> format_finding(DiffFinding("(PR body)", "unavailable"))
    '(PR body): unavailable'
    """
    detail = ", ".join(finding.categories)
    if not detail and finding.reason:
        detail = f"({finding.reason})"
    return f"{finding.where}: " + " ".join([finding.decision, detail]).strip()


#: The same text whatever the settings of the machine: from the top of the checkout, a name
#: for each file, no other program, and a submodule as the line git writes for it.
_DIFF = (
    *("diff", "--diff-filter=d", "--no-relative", "--no-renames", "--no-color"),
    *("--no-ext-diff", "--no-textconv", "--submodule=short", "--ignore-submodules=none"),
)


def _git(repo_dir, *args: str) -> bytes:
    done = subprocess.run(
        # names as they are committed, not quoted nor recomposed (macOS)
        ["git", "-c", "core.quotepath=off", "-c", "core.precomposeunicode=false", *args],
        capture_output=True,
        check=True,
        cwd=repo_dir,
        env={**os.environ, "GIT_LITERAL_PATHSPECS": "1"},  # a file name is not a pattern
    )
    return done.stdout  # not in text mode: a lone carriage return would end a line


def added_lines(base: str = "origin/main", *, repo_dir=None, head: str = "HEAD"):
    """The lines a diff from ``base`` adds, by file (everything but deletions; renames count as adds).

    Each file is diffed on its own, by its literal name, and only lines inside hunks are
    taken, so no added line can pass for a file header. A binary file maps to ``[BINARY]``;
    a file that adds no lines (empty, mode-only) maps to ``[]``: its name is still checked.
    ``repo_dir`` may be any folder of the checkout. Raises ``RuntimeError`` when git counts
    lines in a file and shows none.

    >>> added_lines.__name__
    'added_lines'
    """
    rng = f"{base}...{head}"
    up = os.fsdecode(_git(repo_dir, "rev-parse", "--show-cdup")).removesuffix("\n")
    top = os.path.join(repo_dir or os.curdir, up)
    added: dict[str, list[str]] = {}
    for entry in filter(None, _git(top, *_DIFF, "--numstat", "-z", rng).split(b"\0")):
        count, _, name = entry.split(b"\t", 2)
        diff = _git(top, *_DIFF, "--unified=0", rng, "--", os.fsdecode(name))
        lines, in_hunk = [], False
        # git ends its lines with a line feed and nothing else
        for line in diff.decode("utf-8", "replace").split("\n"):
            if line.startswith("diff --git "):
                in_hunk = False
            elif line.startswith("@@"):
                in_hunk = True
            elif in_hunk and line.startswith("+"):
                lines += line[1:].removesuffix("\r").split("\r")
            elif not in_hunk and line.startswith("Binary files "):
                lines = [BINARY]
        if not diff or (not lines and count not in (b"0", b"-")):  # "-": binary
            raise RuntimeError("the lines of a changed file could not be read")
        # a file with no added lines is still a published name
        shown = name.decode("utf-8", "backslashreplace")
        added[shown] = added.get(shown, []) + lines
    return added


def chunks(lines: list[str], *, size: int = CHUNK) -> Iterator[str]:
    """``lines`` joined into texts of at most about ``size`` characters, never splitting a line.

    >>> list(chunks(["ab", "cd", "ef"], size=5))
    ['ab\\ncd', 'ef']
    """
    chunk, total = [], 0
    for line in lines:
        if total + len(line) > size and chunk:
            yield "\n".join(chunk)
            chunk, total = [], 0
        chunk.append(line)
        total += len(line) + 1
    if chunk:
        yield "\n".join(chunk)


def resolve_target(repo, repo_dir, *, attended, check_kwargs):
    """``(repo, repo_dir, public)`` for the checks of one change: the target is asked once.

    Mirrors what :func:`pubcheck.check` does per call (origin of ``repo_dir`` when no
    ``repo``; a fresh GitHub lookup when unattended, the shared cache when attended), so
    that N chunks make one lookup, not N. A target that cannot be named stays as given
    (``public`` None); an unknown visibility is public, as in :func:`pubcheck.check`.
    """
    # a known, non-public audience (shared, or house, which implies it): nothing to ask
    if check_kwargs.get("shared") or check_kwargs.get("house"):
        return repo, None if repo else repo_dir, None
    budget = Budget(
        settings({"budget_seconds": check_kwargs.get("budget")})["budget_seconds"]
    )
    remote = None
    if not repo:
        repo, remote = origin(repo_dir or os.getcwd(), budget=budget)
    if not repo:
        return None, repo_dir or os.getcwd(), None
    if attended:
        private = lookup_visibility(
            repo, cached_visibility(), budget=budget, remote=remote
        )
    else:
        private = gh_repo_view(repo, budget=budget)
    return repo, None, not private if isinstance(private, bool) else True


def _look_up_named(texts, repo, check_kwargs) -> list[str]:
    """The private repositories the lines of a whole change name (not its file names)."""
    conf = settings({"budget_seconds": check_kwargs.get("budget")})
    named = ["\n".join(lines) for lines in texts.values() if lines != [BINARY]]
    private, unanswered = look_up_named(
        named,
        cached_visibility(),
        budget=Budget(conf["budget_seconds"]),
        owners=[conf["private_owner"]] if conf["private_owner"] else (),
        skip_owners=(check_kwargs.get("house") and check_kwargs.get("house_owners"))
        or (),
        target=repo,
        limit=NAMED_LOOKUPS_IN_CHANGE,
        seconds=NAMED_SECONDS_IN_CHANGE,
    )
    if unanswered and check_kwargs.get("log"):
        log_event(
            writer=check_kwargs.get("writer", "pubcheck"),
            event="named_lookup_gap",
            surface="diff",
            unanswered=unanswered,
        )
    return private


def check_texts(
    texts: Mapping[str, list[str]],
    *,
    repo: str | None = None,
    repo_dir=None,
    attended: bool = False,
    check=None,
    chunk_size: int = CHUNK,
    **check_kwargs,
) -> list[DiffFinding]:
    """Check each text of ``texts`` (lines by place) and return the findings, in place order.

    ``attended`` says somebody reads the result (a hosted runner has no name registry, so
    the generic detectors run and a missing registry does not hold): otherwise the check
    runs unattended and fails closed. ``check`` is the check function (default
    :func:`pubcheck.check`); ``check_kwargs`` go to it (``surface=``, ``budget=``…).
    """
    if bad := set(check_kwargs) & {"more", "public", "unattended", "repo", "repo_dir"}:
        raise TypeError(f"set by check_texts, not passable: {sorted(bad)}")
    if own_check := check is None:
        from pubcheck import check
    repo, repo_dir, public = resolve_target(
        repo, repo_dir, attended=attended, check_kwargs=check_kwargs
    )
    if public is not None:
        check_kwargs = {**check_kwargs, "public": public}
    if own_check and not attended and public is not False:
        # once for the whole change, not once a file
        with suppress(Exception):  # what failed fails, and is reported, in each check
            named = _look_up_named(texts, repo, check_kwargs)
            check_kwargs = {**check_kwargs, "named_private": named}
    out = []
    for where, lines in sorted(texts.items()):
        if lines == [BINARY]:
            out.append(
                DiffFinding(where, "unavailable", reason="binary file, not scanned")
            )
            continue
        # a decorator is not a mention of anyone: drop the name, check the rest of the line
        lines = (
            [_DECORATOR.sub("", line) for line in lines]
            if where.endswith(".py")
            else lines
        )
        worst, categories, reason = None, set(), None
        for text in chunks(lines, size=chunk_size) if lines else [""]:
            kwargs = {"surface": "diff", "log": False, **check_kwargs}
            verdict = check(
                text,
                repo=repo,
                repo_dir=None if repo else (repo_dir or os.getcwd()),
                more=[where],
                unattended=not attended,
                **kwargs,
            )
            if verdict.exit_code:
                categories.update(verdict.categories)
                if worst is None or verdict.exit_code > worst.exit_code:
                    worst = verdict
                reason = reason or getattr(verdict, "reason", None)
        if worst is not None:
            out.append(
                DiffFinding(where, worst.decision, sorted(categories), reason=reason)
            )
    return out


def check_diff(
    base: str = "origin/main",
    *,
    repo: str | None = None,
    repo_dir=None,
    body: str | Path | None = None,
    attended: bool = False,
    head: str = "HEAD",
    **check_kwargs,
) -> list[DiffFinding]:
    """What a change adds, checked for publication to ``repo``: the findings (empty: all pass).

    ``base`` is what the change is compared with (``base...head``, run in ``repo_dir``,
    default the current directory). ``body`` is a file holding the PR body, checked as one
    more text. With neither ``repo`` nor a ``repo_dir`` origin that names one, the target
    is presumed public. ``attended`` and the rest are as in :func:`check_texts`.
    """
    texts = added_lines(base, repo_dir=repo_dir, head=head)
    if body:
        texts[BODY] = Path(body).read_text(encoding="utf-8").splitlines()
    return check_texts(
        texts, repo=repo, repo_dir=repo_dir, attended=attended, **check_kwargs
    )


def exit_code(findings: list[DiffFinding]) -> int:
    """The exit code of a set of findings: 0 none, 1 a flag, 2 something could not be checked.

    >>> exit_code([]), exit_code([DiffFinding("a", "flag")])
    (0, 1)
    """
    return max((f.exit_code for f in findings), default=0)
