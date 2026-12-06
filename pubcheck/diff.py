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

import subprocess
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pubcheck.base import MAX_TEXT

#: The place name of the PR body among the checked texts.
BODY = "(PR body)"
#: Characters per check; below ``MAX_TEXT`` (longer texts are held unchecked) with room for ``more``.
CHUNK = MAX_TEXT - 10_000
#: Stands for a binary file's content: it cannot be read, so it does not pass.
BINARY = "\0binary"


@dataclass
class DiffFinding:
    """One text of a change that did not pass: where, the decision and the categories."""

    where: str
    decision: str
    categories: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        """1 for a flag, 2 for anything that could not be checked."""
        return 1 if self.decision == "flag" else 2


def format_finding(finding: DiffFinding) -> str:
    """``path: decision categories``: the line a caller prints for one finding.

    >>> format_finding(DiffFinding("(PR body)", "unavailable"))
    '(PR body): unavailable'
    """
    return f"{finding.where}: " + " ".join(
        [finding.decision, ", ".join(finding.categories)]
    ).strip()


def _git(repo_dir, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        capture_output=True,
        text=True,
        check=True,
        cwd=repo_dir,
    )
    return done.stdout


def added_lines(base: str = "origin/main", *, repo_dir=None, head: str = "HEAD"):
    """The lines a diff from ``base`` adds, by file (added and modified files; renames count as adds).

    Each file is diffed on its own and only lines inside hunks are taken, so no added line
    can pass for a file header. A binary file maps to ``[BINARY]``.

    >>> added_lines.__name__
    'added_lines'
    """
    rng = f"{base}...{head}"
    names = _git(
        repo_dir, "diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM", rng
    ).split("\0")
    added: dict[str, list[str]] = {}
    for path in filter(None, names):
        diff = _git(
            repo_dir, "diff", "--unified=0", "--no-color", "--no-renames", rng, "--", path
        )
        lines, in_hunk = [], False
        for line in diff.splitlines():
            if line.startswith("@@"):
                in_hunk = True
            elif in_hunk and line.startswith("+"):
                lines.append(line[1:])
            elif not in_hunk and line.startswith("Binary files "):
                lines = [BINARY]
        if lines:
            added[path] = lines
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
    if check is None:
        from pubcheck import check
    out = []
    for where, lines in sorted(texts.items()):
        if lines == [BINARY]:
            out.append(DiffFinding(where, "unavailable", ["binary, not scanned"]))
            continue
        if where.endswith(".py"):  # a decorator line is not a mention of anyone
            lines = [line for line in lines if not line.lstrip().startswith("@")]
        for text in chunks(lines, size=chunk_size):
            kwargs = {"surface": "diff", "log": False, **check_kwargs}
            if repo is None:
                kwargs["repo_dir"] = repo_dir
            verdict = check(
                text,
                repo=repo,
                more=[where],
                unattended=not attended,
                public=True if repo is None and repo_dir is None else None,
                **kwargs,
            )
            if verdict.exit_code:
                out.append(DiffFinding(where, verdict.decision, verdict.categories))
                break  # one line per text: the rest of a flagged file adds nothing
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
