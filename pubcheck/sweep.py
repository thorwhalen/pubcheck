"""Audit what was already published: gather an account's public texts, scan them with pubcheck.

``pubcheck.check`` judges one text before it is posted. A sweep answers the other question:
*which of the texts already posted would be flagged now?* Two steps, each resumable:

1. :func:`gather` finds every issue and PR the account created or updated in a window
   (``gh search``, split by day because search caps at 1000 results, throttled), fetches
   each one's title, body, comments, reviews, review comments and PR commit messages in one
   GraphQL query, and keeps the author's own texts created inside the window in repos that
   are public. Every response is cached, so a run stopped by a rate limit resumes.
2. :func:`scan` runs each unit through :func:`pubcheck.check` and records, per flagged unit,
   only categories, the rule names behind them, the URL and a hash of the text, never the
   text or a matched term.

A unit is ``{repo, kind, number, url, ref, created, text}``; ``ref`` is what a later edit
needs (the issue or PR number for a body, the node id for a comment, the sha for a commit).
Rewriting texts in place is deliberately not part of this module: it needs explicit rules
and a diff review, and a real credential is a rotation, never an edit.

The two gaps a sweep exposes in the single-text check are handled here, by seam: *other
machines' paths* (:data:`EXTRA_PATTERNS`, passed as ``extra_patterns``) and *credential
false positives* on commit SHAs and prose such as ``pass: tests`` (:func:`mask_noise`).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

#: ``gh`` is the one external dependency: a callable ``(args) -> parsed JSON or None``.
GhRunner = Callable[[tuple[str, ...]], object]

SEARCH_CAP = 1000
SEARCH_PAUSE = 3.0  # seconds between searches (GitHub's secondary rate limit)
RETRIES = 6

#: Patterns a text can carry from another machine of the same fleet, by category. The
#: single-text check knows only the local home folder; a sweep reads text written anywhere.
EXTRA_PATTERNS: Mapping[str, str] = {
    "abs-path": r"(?<![\w.$])/(?:Users|home)/[A-Za-z][\w.-]*|(?<![\w.$])/root/[\w.-]+",
}

_SHA = re.compile(r"\b(?:[0-9a-f]{40}|[0-9a-f]{64})\b")
_PASS_WORD = re.compile(r"(?i)\b(pass(?:word)?)(\s*[:=]\s*)([A-Za-z]+)\b")
_QUERY = """
query($owner:String!,$name:String!,$n:Int!){repository(owner:$owner,name:$name){
 issueOrPullRequest(number:$n){
  __typename
  ... on Issue { title body url author{login} createdAt
    comments(first:100){nodes{id body url author{login} createdAt}} }
  ... on PullRequest { title body url author{login} createdAt
    comments(first:100){nodes{id body url author{login} createdAt}}
    reviews(first:50){nodes{id body url author{login} createdAt
      comments(first:50){nodes{id body url author{login} createdAt}}}}
    commits(first:100){nodes{commit{oid message committedDate}}}
    mergeCommit{oid message} }
 }}}
"""


def gh_json(args: tuple[str, ...]) -> object:
    """Run ``gh`` and parse its JSON output; ``None`` on any failure (the caller retries)."""
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout or "null")
    except ValueError:
        return None


def mask_noise(text: str, *, is_word: Callable[[str], bool] | None = None) -> str:
    """Hide what the generic credential shape mistakes for a secret, for the scan only.

    A 40- or 64-hex commit SHA, and a ``pass:`` / ``password=`` whose value is a plain word
    (``pass: tests``) are replaced by a placeholder. ``is_word`` decides what a plain word is
    (default: pubcheck's stop-word and system-dictionary test); with none, only SHAs go.

    >>> mask_noise("merged 0123456789abcdef0123456789abcdef01234567 (pass: tests)", is_word=lambda w: True)
    'merged <sha> (pass: <word>)'
    """
    text = _SHA.sub("<sha>", text)
    if is_word is None:
        from pubcheck.detectors import dictionary_words, is_common

        is_word = is_common if dictionary_words() else (lambda w: False)
    return _PASS_WORD.sub(
        lambda m: f"{m[1]}{m[2]}<word>" if is_word(m[3]) else m[0], text
    )


# --- gather -----------------------------------------------------------------------------


def _days(since: date, until: date) -> Iterator[tuple[str, str]]:
    d = since
    while d < until:
        yield d.isoformat(), (d + timedelta(days=1)).isoformat()
        d += timedelta(days=1)


def _cached(
    path: Path,
    fetch: Callable[[], object],
    *,
    retries: int = RETRIES,
    pause: float = 30.0,
):
    if path.exists():
        return json.loads(path.read_text())
    for attempt in range(retries):
        res = fetch()
        if res is not None:
            path.write_text(json.dumps(res))
            return res
        time.sleep(pause * (attempt + 1))
    return None


def find_targets(
    owners: Iterable[str],
    since: date,
    until: date,
    *,
    cache: Path,
    gh: GhRunner = gh_json,
    pause: float = SEARCH_PAUSE,
) -> dict[tuple[str, int], str]:
    """``{(repo, number): 'prs'|'issues'}`` created or updated in ``[since, until)``, day by day."""
    out: dict[tuple[str, int], str] = {}
    for owner in owners:
        for kind in ("prs", "issues"):
            for qual in ("created", "updated"):
                for a, b in _days(since, until):
                    f = cache / f"search__{kind}__{owner}__{qual}__{a}.json"

                    def search(kind=kind, owner=owner, qual=qual, a=a, b=b):
                        res = gh(
                            (
                                "search",
                                kind,
                                "--owner",
                                owner,
                                f"--{qual}={a}..{b}",
                                "--limit",
                                str(SEARCH_CAP),
                                "--json",
                                "number,repository",
                            )
                        )
                        time.sleep(pause)
                        return res

                    res = _cached(f, search, pause=pause)
                    if res and len(res) >= SEARCH_CAP:
                        print(
                            f"warning: search cap hit for {owner} {kind} {qual} {a}",
                            file=sys.stderr,
                        )
                    for it in res or []:
                        out[(it["repository"]["nameWithOwner"], it["number"])] = kind
    return out


def public_repos(
    repos: Iterable[str], *, cache: Path, gh: GhRunner = gh_json
) -> set[str]:
    """The repos GitHub says are public; the answers are cached, an unknown one is left out."""
    f = cache / "visibility.json"
    known: dict = json.loads(f.read_text()) if f.exists() else {}

    def one(repo: str):
        d = gh(("api", f"repos/{repo}"))
        return repo, (
            None
            if not isinstance(d, dict)
            else ("private" if d.get("private") else "public")
        )

    todo = [r for r in repos if known.get(r) is None]
    with ThreadPoolExecutor(8) as ex:
        known.update(dict(ex.map(one, todo)))
    f.write_text(json.dumps(known, indent=1))
    return {r for r, v in known.items() if v == "public"}


def fetch_item(
    repo: str, number: int, *, cache: Path, gh: GhRunner = gh_json
) -> dict | None:
    """One issue or PR with its comments, reviews and commits, from the cache or GraphQL."""
    owner, name = repo.split("/")

    def go():
        d = gh(
            (
                "api",
                "graphql",
                "-f",
                f"query={_QUERY}",
                "-F",
                f"owner={owner}",
                "-F",
                f"name={name}",
                "-F",
                f"n={number}",
            )
        )
        return (
            ((d or {}).get("data") or {}).get("repository", {}).get("issueOrPullRequest")
            if isinstance(d, dict)
            else None
        )

    return _cached(
        cache / f"{repo.replace('/', '__')}__{number}.json", go, retries=3, pause=10.0
    )


def units_of(
    repo: str, number: int, node: Mapping, *, since: str, until: str, author: str | None
) -> Iterator[dict]:
    """The author's texts of one item created in ``[since, until)`` (commit messages: any author)."""
    login = lambda x: (x.get("author") or {}).get("login")
    inside = lambda t: bool(t) and since <= t[:10] < until
    mine = lambda x: author is None or login(x) == author
    kind = "pr" if node["__typename"] == "PullRequest" else "issue"

    def unit(k, url, ref, created, text):
        return dict(
            repo=repo,
            kind=k,
            number=number,
            url=url,
            ref=ref,
            created=created,
            text=text or "",
        )

    if inside(node["createdAt"]) and mine(node):
        yield unit(
            f"{kind}-body",
            node["url"],
            number,
            node["createdAt"],
            f"{node['title']}\n\n{node['body'] or ''}",
        )
    for c in node["comments"]["nodes"]:
        if inside(c["createdAt"]) and mine(c):
            yield unit(f"{kind}-comment", c["url"], c["id"], c["createdAt"], c["body"])
    if kind != "pr":
        return
    for r in node["reviews"]["nodes"]:
        if r["body"] and inside(r["createdAt"]) and mine(r):
            yield unit("pr-review", r["url"], r["id"], r["createdAt"], r["body"])
        for c in r["comments"]["nodes"]:
            if inside(c["createdAt"]) and mine(c):
                yield unit(
                    "pr-review-comment", c["url"], c["id"], c["createdAt"], c["body"]
                )
    commits = [c["commit"] for c in node["commits"]["nodes"]]
    if node.get("mergeCommit"):
        commits.append({**node["mergeCommit"], "committedDate": node["createdAt"]})
    for c in commits:
        if inside(c.get("committedDate")):
            yield unit(
                "commit-msg",
                f"https://github.com/{repo}/commit/{c['oid']}",
                c["oid"],
                c["committedDate"],
                c["message"],
            )


def gather(
    owners: Iterable[str],
    since: date,
    until: date,
    *,
    cache: Path,
    author: str | None = None,
    gh: GhRunner = gh_json,
    workers: int = 6,
    pause: float = SEARCH_PAUSE,
) -> Iterator[dict]:
    """Yield the units of every public item the owners' accounts touched in ``[since, until)``."""
    cache.mkdir(parents=True, exist_ok=True)
    targets = find_targets(owners, since, until, cache=cache, gh=gh, pause=pause)
    public = public_repos({r for r, _ in targets}, cache=cache, gh=gh)
    keys = sorted(k for k in targets if k[0] in public)
    print(
        f"{len(targets)} items, {len(keys)} in {len({r for r, _ in keys})} public repos",
        file=sys.stderr,
    )
    with ThreadPoolExecutor(workers) as ex:
        for (repo, n), node in zip(
            keys, ex.map(lambda k: fetch_item(*k, cache=cache, gh=gh), keys)
        ):
            if node is None:
                print(f"missing {repo}#{n}", file=sys.stderr)
                continue
            yield from units_of(
                repo,
                n,
                node,
                since=since.isoformat(),
                until=until.isoformat(),
                author=author,
            )


# --- scan -------------------------------------------------------------------------------


def scan(
    units: Iterable[Mapping],
    *,
    check: Callable | None = None,
    extra_patterns: Mapping[str, str] | None = None,
    budget: float = 20.0,
    mask: Callable[[str], str] = mask_noise,
) -> Iterator[dict]:
    """Yield one hit per flagged unit: categories, rule names, URL and a hash, never the text."""
    if check is None:
        from pubcheck.core import check
    extra = {
        k: re.compile(v)
        for k, v in (EXTRA_PATTERNS if extra_patterns is None else extra_patterns).items()
    }
    for u in units:
        text = u.get("text") or ""
        v = check(
            mask(text),
            repo=u["repo"],
            public=True,
            unattended=False,
            surface="git commit" if u["kind"] == "commit-msg" else "text",
            log=False,
            budget=budget,
        )
        cats = [c for c, _ in v.findings if c != "credential"]
        creds = sorted(
            {name for c, name in v.findings if c == "credential"}
        )  # rule names only
        cats += [cat for cat, p in extra.items() if p.search(text)]
        if cats or creds:
            yield {
                **{k: u[k] for k in ("repo", "kind", "number", "url", "ref", "created")},
                "categories": sorted(set(cats) | ({"credential"} if creds else set())),
                "credential_rules": creds,
                "decision": v.decision,
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
            }


def sweep(
    owners: Iterable[str],
    since: date,
    until: date,
    out_dir: Path,
    *,
    author: str | None = None,
    gh: GhRunner = gh_json,
    check: Callable | None = None,
    pause: float = SEARCH_PAUSE,
) -> dict[str, int]:
    """Gather then scan; writes ``units.jsonl`` and ``hits.jsonl`` in ``out_dir``; returns counts by category."""
    out_dir.mkdir(parents=True, exist_ok=True)
    units = list(
        gather(
            owners,
            since,
            until,
            cache=out_dir / "cache",
            author=author,
            gh=gh,
            pause=pause,
        )
    )
    with (out_dir / "units.jsonl").open("w") as f:
        f.writelines(json.dumps(u) + "\n" for u in units)
    counts: Counter[str] = Counter()
    with (out_dir / "hits.jsonl").open("w") as f:
        for hit in scan(units, check=check):
            f.write(json.dumps(hit) + "\n")
            counts.update(hit["categories"])
    counts["units"] = len(units)
    return dict(counts)
