"""The command line: ``public-text-guard check --repo OWNER/REPO [--unattended]``, the text on stdin.

Exit 0 pass (or override), 1 flag, 2 unavailable; one JSON object on stdout naming the
decision and the categories, never the text (the matched terms only with ``--terms``, for a
local author who has to reword). ``--unattended`` is for a writer nobody reads before the
post goes out: @mentions are held, and a missing registry or any failure is ``unavailable``.
``public-text-guard diff [BASE] [--repo OWNER/REPO] [--body FILE] [--attended]`` checks what
a change adds, file by file (and a PR body), one ``path: decision categories`` line per
finding, with the same exit codes.
``public-text-guard pre-push REMOTE URL`` is git's ``pre-push`` hook (:mod:`pubcheck.push`).
``public-text-guard history OWNER/REPO... [--owner OWNER] [--package]`` sweeps what
repositories already hold (:mod:`pubcheck.history`): one JSON line each, exit 0 nothing found,
1 something, 2 a repository not read whole.
``--hold TARGET`` (unattended) also files a held post as a desk item and adds its URL to
the JSON as ``desk_item``.

``--budget`` is counted from the moment the command starts, and ``--deadline`` (a Unix
time, ``time.time()``) is the moment its caller gives up; the lookups stop
``FINISH_RESERVE`` seconds before the earlier of the two, so the command answers even on
a loaded machine, where starting Python alone can take seconds. A caller that kills the
command at a deadline should pass it: only the caller knows when it started waiting.

Usage from a script::

    printf '%s' "$BODY" | public-text-guard check --repo octo/app --unattended
"""

from __future__ import annotations

import argparse
import json
import sys
import time

_STARTED = time.monotonic()  # as early as the command can tell: its budget starts here


def effective_budget(budget, deadline=None, *, started, reserve=None, default=None):
    """Seconds the lookups may take: what is left of ``budget`` since ``started`` and
    before ``deadline`` (Unix time), less ``reserve``; never negative.

    >>> now = time.monotonic()
    >>> effective_budget(10, started=now, reserve=1) <= 9
    True
    >>> effective_budget(10, time.time() + 3, started=now, reserve=1) <= 2
    True
    >>> effective_budget(10, time.time() - 5, started=now, reserve=1)
    0.0
    """
    from pubcheck.base import FINISH_RESERVE, settings

    reserve = FINISH_RESERVE if reserve is None else reserve
    if budget is None:
        budget = default if default is not None else settings()["budget_seconds"]
    left = budget - (time.monotonic() - started)
    if deadline is not None:
        left = min(left, deadline - time.time())
    return max(left - reserve, 0.0)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="public-text-guard", description=__doc__.splitlines()[0]
    )
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check the text on stdin for publication to --repo")
    c.add_argument("--repo", help="OWNER/REPO the text goes to (none: presumed public)")
    c.add_argument(
        "--repo-dir",
        help="a checkout whose origin is the target, when --repo is not given",
    )
    c.add_argument("--title", help="a title published with the text")
    c.add_argument(
        "--unattended",
        action="store_true",
        help="nobody reads it first: fail closed, hold @mentions",
    )
    c.add_argument(
        "--public",
        action="store_true",
        help="the target is known to be public: skip the lookup",
    )
    c.add_argument(
        "--surface",
        default="cli",
        help="what posts it (git commit, gh issue create…), for the log",
    )
    c.add_argument(
        "--override", help="publish despite findings, for this reason (logged)"
    )
    c.add_argument(
        "--terms", action="store_true", help="include the matched terms (local use only)"
    )
    c.add_argument(
        "--hold",
        metavar="TARGET",
        help="on a hold, file a desk item for TARGET (e.g. github:o/r)",
    )
    c.add_argument(
        "--budget",
        type=float,
        help="seconds for the whole check, from the command's start",
    )
    c.add_argument(
        "--deadline",
        type=float,
        help="Unix time at which the caller gives up; the check answers before it",
    )
    c.add_argument("--session", help="a session id for the log")
    d = sub.add_parser(
        "diff",
        help="check what a change adds (the added lines of each file, plus a PR body)",
    )
    d.add_argument(
        "base",
        nargs="?",
        default="origin/main",
        help="compare BASE...HEAD (default origin/main)",
    )
    d.add_argument(
        "--repo", help="OWNER/REPO the change goes to (default: origin of --repo-dir)"
    )
    d.add_argument(
        "--repo-dir", help="the checkout to diff (default: the current directory)"
    )
    d.add_argument(
        "--body", metavar="FILE", help="a file holding the PR body, checked too"
    )
    d.add_argument(
        "--attended",
        action="store_true",
        help="somebody reads the result (e.g. a hosted runner with no name registry): do not fail closed",
    )
    for verb, what in (
        (
            "accept",
            "approve, once, the held post with this key: sending the same post again passes",
        ),
        ("ignore", "drop the held post with this key: its desk item is closed"),
    ):
        v = sub.add_parser(verb, help=what)
        v.add_argument("key", help="the key on the desk item (hold key)")
    g = sub.add_parser(
        "pre-push",
        help="git's pre-push hook: check what a push adds (the refs on stdin)",
    )
    g.add_argument("remote", help="the remote's name, as git gives it")
    g.add_argument("url", help="the remote's URL, as git gives it")
    g.add_argument(
        "--repo-dir", help="the checkout that is pushed (default: the current directory)"
    )
    h = sub.add_parser(
        "history",
        help="sweep what public repositories already hold: files, history, source package",
    )
    h.add_argument(
        "repos",
        nargs="*",
        metavar="REPO",
        help="OWNER/REPO, or the path of a checkout (./app), which makes its clone quick",
    )
    h.add_argument(
        "--owner",
        action="append",
        default=[],
        help="also every public repository of this owner, forks aside (repeatable)",
    )
    h.add_argument(
        "--package",
        action="store_true",
        help="also the newest source package on PyPI",
    )
    h.add_argument(
        "--seconds", type=float, help="the most one repository may take (default 600)"
    )
    h.add_argument(
        "--out",
        metavar="FILE",
        help="where the lines are kept, to resume from (default: beside the check's log)",
    )
    h.add_argument(
        "--again",
        action="store_true",
        help="read again what was read whole in the last day and has not changed",
    )
    w = sub.add_parser(
        "sweep",
        help="audit texts already published: gather an account's public texts, scan them",
    )
    w.add_argument(
        "--owner",
        action="append",
        required=True,
        help="a GitHub owner to search (repeatable)",
    )
    w.add_argument("--since", required=True, help="first day of the window, YYYY-MM-DD")
    w.add_argument(
        "--until", help="day after the last day of the window (default: tomorrow)"
    )
    w.add_argument(
        "--author", help="only texts written by this login (commit messages: any author)"
    )
    w.add_argument(
        "--out",
        default="pubcheck-sweep",
        help="folder for units.jsonl, hits.jsonl and the cache",
    )
    w.add_argument(
        "--fix",
        action="store_true",
        help="dry run: plan rewrites of flagged texts (home paths only) into fixes.jsonl with diffs",
    )
    w.add_argument(
        "--apply",
        action="store_true",
        help="with --fix: really edit the texts on GitHub (default is the dry run)",
    )
    return p


def main(argv=None) -> int:
    """Run the CLI; returns the exit code (0 pass, 1 flag, 2 unavailable)."""
    args = _parser().parse_args(argv)
    if args.command == "sweep":
        return _sweep(args)
    if args.command == "history":
        return _history(args)
    if args.command in ("accept", "ignore"):
        return _verb(args)
    if args.command == "diff":
        return _diff(args)
    if args.command == "pre-push":
        from pubcheck.push import main as pre_push

        return pre_push(args.remote, args.url, repo_dir=args.repo_dir)
    try:
        from pubcheck.core import check

        text = sys.stdin.read()
        verdict = check(
            text,
            repo=args.repo,
            repo_dir=args.repo_dir,
            title=args.title,
            unattended=args.unattended,
            public=True if args.public else None,
            surface=args.surface,
            override=args.override,
            budget=effective_budget(args.budget, args.deadline, started=_STARTED),
            writer="cli",
            context={"session": args.session} if args.session else None,
        )
        out = verdict.to_json(terms=args.terms)
        if args.hold and verdict.held:
            from pubcheck.hold import file_hold

            from pubcheck.base import Budget

            left = effective_budget(args.budget, args.deadline, started=_STARTED)
            filed = file_hold(
                verdict,
                target=args.hold,
                text=text,
                title=args.title,
                budget=Budget(left),
            )
            out["desk_item"] = filed.get("url") or f"not filed: {filed.get('reason')}"
        print(json.dumps(out))
        return verdict.exit_code
    except Exception as error:  # the check could not be made
        print(
            json.dumps(
                {
                    "decision": "unavailable",
                    "reason": f"the check failed ({type(error).__name__})",
                }
            )
        )
        return 2


def _diff(args) -> int:
    """Check a change: one ``path: decision categories`` line per text that does not pass.

    Exit 0 all pass, 1 a flag, 2 something could not be checked. Never prints the text.
    """
    from pubcheck.diff import check_diff, exit_code, format_finding

    try:
        found = check_diff(
            args.base,
            repo=args.repo,
            repo_dir=args.repo_dir,
            body=args.body,
            attended=args.attended,
        )
    except Exception as error:  # the diff could not be read or checked
        print(f"unavailable: the diff check failed ({type(error).__name__})")
        return 2
    for finding in found:
        print(format_finding(finding))
    print(f"pubcheck diff: {len(found)} not passing", file=sys.stderr)
    return exit_code(found)


def _verb(args) -> int:
    """``accept KEY`` approves a held post once; ``ignore KEY`` closes its desk item.

    Exit 0 done, 1 no hold has that key (or the desk item could not be updated).
    """
    import re

    from pubcheck.hold import approve, resolve_hold

    if not re.fullmatch(r"[0-9a-f]{16}", args.key):
        print(
            json.dumps(
                {"decision": args.command, "done": False, "reason": "not a hold key"}
            )
        )
        return 1
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        reason = "the owner runs this in a terminal: an unattended caller cannot approve its own post"
        print(json.dumps({"decision": args.command, "done": False, "reason": reason}))
        return 1
    if args.command == "accept":
        done = approve(args.key)
    else:
        done = resolve_hold(args.key, "ignored").get("resolved", False)
    print(json.dumps({"decision": args.command, "done": bool(done)}))
    return 0 if done else 1


def _sweep(args) -> int:
    """Run a sweep; prints the counts by category as one JSON line, hits are in ``--out``."""
    from datetime import date, timedelta
    from pathlib import Path

    from pubcheck.sweep import sweep

    until = (
        date.fromisoformat(args.until) if args.until else date.today() + timedelta(days=1)
    )
    counts = sweep(
        args.owner,
        date.fromisoformat(args.since),
        until,
        Path(args.out),
        author=args.author,
    )
    if args.fix or args.apply:
        counts["fixes"] = _fix(Path(args.out), apply=args.apply)
    print(json.dumps(counts))
    return 1 if len(counts) > 1 else 0  # 1 when anything was flagged


def _history(args) -> int:
    """Sweep repositories: one JSON line each on stdout, as soon as it is known."""
    from pubcheck.history import FRESH_SECONDS, SWEEP_SECONDS, exit_code, sweep_history

    if not (args.repos or args.owner):
        print("history: name a repository, or an --owner", file=sys.stderr)
        return 2
    if args.seconds is not None and args.seconds <= 0:
        print("history: --seconds must be more than 0", file=sys.stderr)
        return 2
    lines = []
    try:
        for line in sweep_history(
            args.repos,
            owners=args.owner,
            out=args.out,
            package=args.package,
            seconds=SWEEP_SECONDS if args.seconds is None else args.seconds,
            fresh_seconds=0 if args.again else FRESH_SECONDS,
        ):
            print(json.dumps(line), flush=True)
            lines.append(line)
    except (OSError, RuntimeError, ValueError) as error:  # what was asked cannot be done
        print(f"history: {error}", file=sys.stderr)
        return 2
    if any(line["names"] != "checked" for line in lines):
        print("history: the registry's names were not all looked for", file=sys.stderr)
    return exit_code(lines)


def _fix(out, *, apply: bool) -> dict:
    """Plan (and with ``apply``, make) the rewrites of ``out``'s hits; returns counts by outcome."""
    from collections import Counter

    from pubcheck.rewrite import apply_fixes, plan_fixes

    read = lambda n: [json.loads(x) for x in (out / n).read_text().splitlines() if x]
    plans = list(plan_fixes(read("units.jsonl"), read("hits.jsonl")))
    outcomes = (
        [o for _, o in apply_fixes(plans)]
        if apply
        else [p["status"] if p["status"] == "fix" else "skipped" for p in plans]
    )
    (out / "fixes.jsonl").write_text("".join(json.dumps(p) + "\n" for p in plans))
    return dict(Counter(("planned" if o == "fix" else o) for o in outcomes))


if __name__ == "__main__":
    raise SystemExit(main())
