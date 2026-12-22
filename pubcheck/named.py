"""Which repositories a text names, the surest to be one first.

A text is full of ``a/b`` that is no repository (a file, a package scope, "and/or"), and
asking GitHub costs time, so :func:`named_slugs` ranks what it finds and its caller asks
about the first few. It reads the forms people write: a GitHub address (web, API, ssh,
raw), a badge or notebook address that carries one, ``owner/repo#12``, an API path, and a
plain ``owner/repo``, alone or at the start of a longer path. What may be a secret is
left out, since asking about it sends it away: the user name and password of an address,
and, but for what surely is a repository (a GitHub address, an API path, an issue number),
what is written as a password (``password: a/b``, a plain repository there too) and what
reads like random characters (a key, a checksum). These are rules of thumb: they miss a
password with a comma in it, a short piece of a key, on the web a password that reads
like a port, a path and a query (``http://ada:1234/x?y=s@db``), and one after an ssh
host with no ``@`` behind it (``ssh://git@db:s3/cr``), and drop a name that looks like
one, or that a short code follows (``owner/repo/v2/B3/2026Q1/x9``).

>>> named_slugs(["see src/main.py, clientco/merger and acme/vault#12. 3/4"])
['acme/vault', 'clientco/merger', 'src/main.py']
>>> named_slugs(["https://github.com/acme/vault.git, x/y/z and me/notes."], owners=["Me"])
['acme/vault', 'me/notes', 'x/y']
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from pubcheck.detectors import is_common

#: A run of path characters with a slash in it, from where it starts.
_PATH = re.compile(r"(?<![\w.@$~:/-])[\w.@$~:-]*(?:/+[\w.@$~:-]+)+", re.ASCII)
_HOST = re.compile(r"[A-Za-z0-9][\w-]*(?:\.[\w-]+)+", re.ASCII)
#: github.com under the name an ssh configuration gives it for a second account, too.
_GITHUB = (
    r"(?:(?:(?:www|api|ssh|codeload)\.)?github\.com|github\.com-[\w-]+|github\.dev"
    r"|raw\.githubusercontent\.com|ghcr\.io|\w+\.pkg\.github\.com)"
)
_GITHUB_HOST = re.compile(_GITHUB, re.ASCII | re.I)
#: A host's name in an ssh configuration, before a path (a number there is a port), with
#: nothing after it that may be a host: then what precedes that is a password.
_ALIAS = re.compile(
    r"[\w-]+:(?!(?:\d+|port)(?:/|$))(?![^\s\"'<>`]{0,500}@)", re.ASCII | re.I
)
#: What a user name and a password in an address are written with: none of what ends an
#: address in a list, a table, a link or a quote, nor the start of another address.
_CREDENTIALS = r"(?:(?!://)[^\s\"'<>`,;|()\[\]{}]){0,500}"
#: The user name an address starts with, up to the ``@`` before its host: GitHub's, else
#: the first dotted one, else the last. Only after a ``:`` may it hold a slash.
_USER = re.compile(
    rf"://(?!{_GITHUB}[:/]|localhost[:/])(?!(?:[\w-]+\.)+[\w-]+:\d+(?![\w@:]))"
    # nor, on the web, a port or a placeholder for one, then a path and a query, unless an
    # "@" follows that has more than one last word after it, or a ":" before it
    r"(?!(?:(?<=http://)|(?<=https://))"
    r"(?:[\w-]+:\d{1,5}|(?:[\w-]+\.)+[\w-]+:port)/[^\s@?]{0,200}\?[\w.-]+="
    r"(?![^\s\"'<>`]{0,500}(?:@(?![\w-]+(?![\w@:/.?%-]))|:[^\s\"'<>`&:]{0,500}@)))"
    r"(?:[^\s\"'<>`,;|()\[\]{}/:@?#]{0,100}@"
    r"|[^\s\"'<>`,;|()\[\]{}/:@?#]{0,100}:(?!//)(?:"
    rf"{_CREDENTIALS}?@(?={_GITHUB}[:/])"
    rf"|{_CREDENTIALS}?@(?=(?:[\w-]+\.)+[\w-]+(?:[:/]|(?![\w@.-])))"
    rf"|{_CREDENTIALS}@"
    # cut short, by a quote say: no port, so a password
    rf"|(?!\d+(?![\w@:.$~-])|\d*[$@]){_CREDENTIALS}))",
    re.ASCII | re.I,
)
#: What is written as a password: its value, a word or two quoted ones (more is prose).
_PASSWORD = re.compile(
    r"(?:(?:(?<!\d)pass(?:word|wd|phrase)|(?<![\w${])pwd|(?<![^\W_])pass(?==))"
    r"(?:s|_?\d{1,3}|_(?:admin|db|dev|prod|production|root|staging|test|user))?"
    r"[\"'`*_]{0,3}[ \t]{0,9}[:=]=?>?[ \t*]{0,9}|--pass(?:word|wd)?[ \t=]{1,9})"
    r"(\"[^\"\s]+(?: [^\"\s]+)?\"|'[^'\s]+(?: [^'\s]+)?'|`[^`\s]+(?: [^`\s]+)?`|[^\s\"'`<>,;&|()\[\]{}]+)",
    re.I,
)
#: An account's name; an underscore only in those an enterprise manages.
_OWNER = re.compile(r"[A-Za-z0-9][\w-]{0,38}", re.ASCII)
_NAME = re.compile(r"[\w.-]{1,100}", re.ASCII)
#: What a file's name ends with, and a repository's seldom does.
_FILE_ENDING = re.compile(r"\.(?!git$|js$|io$)[a-z]{1,5}$", re.I)
#: What a browser says it is: ``Chrome/120.0.0.0``.
_BROWSER = re.compile(
    r"(?:AppleWebKit|Chrome|Edg|Firefox|Gecko|Mobile|Mozilla|OPR|Safari|Version)/[\d.]+",
    re.I,
)
_ISSUE = re.compile(r"#\d{1,9}(?![^\W_])", re.ASCII)
_NUMBERED = {"issues", "pull", "discussions", "milestone"}
#: What follows a repository in the path of one of its pages.
_PAGES = _NUMBERED | {
    "blob",
    "commit",
    "commits",
    "compare",
    "raw",
    "releases",
    "tree",
    "wiki",
}

#: A piece of a checksum or a key: base64 goes on past the characters of a path.
_ENCODED = re.compile(r"sha\d+-")
_LONG_RUN = re.compile(r"[A-Za-z0-9]{40}")
#: A commit after a repository's name: ``owner/repo@…``, ``owner/repo/tree/…``.
_COMMIT = re.compile(r"(?<=[/@])[0-9a-f]{7,64}(?![\w-])", re.I)
#: The words and runs of capitals or digits a name is made of.
_PIECE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+|\d+")
#: First parts of a GitHub address that are its own pages, not an account.
_GITHUB_PAGES = set(
    "about advisories apps collections contact customer-stories enterprise explore features join login"
    " marketplace new notifications organizations orgs pricing readme search security"
    " sessions settings site sponsors stars topics user-attachments users".split()
)
#: What comes before ``owner/repo`` in the addresses of services built on GitHub.
_CARRIERS = {"gh", "github", "github.com", "repos"}
#: What a badge shows, when that takes more than one part: /github/v/release/owner/repo.
_BADGES = {"actions": 3, "commit-activity": 2, "languages": 2, "v": 2}
#: First parts of a path or a branch name, seldom of a repository.
_DIRECTORIES = set(
    "app apps bin bugfix build chore dist doc docs etc examples feat feature fix fixtures"
    " heads home hotfix lib node_modules opt origin packages private refactor refs release"
    " scripts skills src test tests tmp upstream users usr var".split()
)

#: Words of the trade that go in pairs: CI/CD, stdin/stdout.
_JARGON = set(
    "android async await cd ci client css get html http https id input ios ip js linux"
    " mac macos os output post put server ssh stderr stdin stdout tcp tls ts udp ui url ux"
    " windows".split()
)

ADDRESS, KNOWN_OWNER, PLAIN, LONGER_PATH, TWO_WORDS, FILE, LEAST = range(7)


def _random(text: str) -> bool:
    """Whether ``text`` reads like a key: one very long run, or many short ones in both
    cases and digits.

    >>> _random("wJalrXUtnFEMI/K7MDENG"), _random("TheAlgorithms/Python3")
    (True, False)
    """
    pieces = len(_PIECE.findall(text))
    kinds = any(map(str.isupper, text)) + any(map(str.islower, text))
    kinds += any(map(str.isdigit, text))
    many = kinds == 3 and len(text) >= 16 and pieces >= 6 and pieces * 3 >= len(text)
    return many or bool(_LONG_RUN.search(text))


def _word(part: str) -> bool:
    return is_common(part) or part.lower() in _JARGON


def _without_users(text: str) -> str:
    """``text`` with no user name or password in its addresses; the host of one that had
    them no longer reads as a path (``localhost/app``), but for GitHub's.

    >>> _without_users("postgres://ada:s3/x@db/app, https://ada:s3/x@github.com/acme/vault")
    'postgres://user.db/app, https://github.com/acme/vault'
    """

    def host_only(m):
        bare = _GITHUB_HOST.match(text, m.end())
        # an ssh alias and a path, as git writes them: "git@work:owner/repo"
        scheme = text[max(0, m.start() - 3) : m.start()].lower()
        ssh = m[0] == "://git@" and scheme == "ssh"
        bare = bare or (ssh and _ALIAS.match(text, m.end()))
        return "://" if bare else "://user."

    return _USER.sub(host_only, text)


def _ended(name: str, marks: str) -> str:
    """``name`` without the ``marks`` it ends with, nor the ``.git`` before them."""
    name = name.rstrip(marks)
    return name[:-4] if name.lower().endswith(".git") else name


def _slug(parts: list[str], *, sure: bool = False) -> tuple[str, str] | None:
    """``(owner, name)`` of the first two of ``parts``, or ``None`` when they cannot be, or
    when ``parts`` read like a key and it is not ``sure`` that they name a repository."""
    if len(parts) < 2:
        return None
    owner, name = parts[0], _ended(re.split("[:@~]", parts[1])[0], ".")
    if not _OWNER.fullmatch(owner) or not _NAME.fullmatch(name) or not name.strip("."):
        return None
    if owner.isdigit() and name.isdigit():
        return None
    # a key has none of the ".", "-" and "_" of a file's path
    whole = _COMMIT.sub("", "/".join(parts)).rstrip(".")
    page = len(parts) > 2 and parts[2] in _PAGES
    key = not page and whole.replace("/", "").isalnum() and _random(whole)
    if not sure and (key or _random(f"{owner}/{name}")):
        return None
    return owner, name


def _in_address(host: str, parts: list[str]) -> Iterator[tuple[tuple | None, int]]:
    """What an address on ``host`` names."""
    if _GITHUB_HOST.fullmatch(host):
        if parts[:1] == ["repos"]:
            parts = parts[1:]
        elif host == "api.github.com":
            return
        if parts and parts[0].lower() not in _GITHUB_PAGES:
            yield _slug(parts, sure=True), ADDRESS
        return
    for i, part in enumerate(parts):
        if part in _CARRIERS:
            after = parts[i + 1 :]
            if host.endswith("shields.io"):  # a badge says first what it shows
                after = after[_BADGES.get(after[0], 1) if after else 0 :]
            yield _slug(after), KNOWN_OWNER
            return


def _in_path(path: str, following: str) -> Iterator[tuple[tuple | None, int]]:
    """What one path-like piece of a text names, as ``((owner, name), rank)``."""
    if path.startswith(("_", "~~")):  # emphasis, not a name
        path = path.strip("_~")
    path = path.lstrip("-").partition("://")[2] or path.lstrip("-")
    parts = [p for p in path.split("/") if p]
    if not parts:
        return
    host, colon, rest = parts[0].rpartition("@")[2].partition(":")
    if _HOST.fullmatch(host):
        ssh = [rest] if rest and not rest.isdigit() else []  # else a port
        yield from _in_address(host.lower(), ssh + parts[1:])
        return
    scoped = parts[0].startswith("@")
    parts[0] = parts[0].lstrip("@").rpartition(":")[2]  # "repo:owner/name"
    longer = path.startswith("/") or len(parts) > 2
    prefix = 0
    while prefix < len(parts) and (
        parts[prefix] in ("", ".", "..", "~") or parts[prefix].startswith("$")
    ):
        prefix, longer = prefix + 1, True
    parts = parts[prefix:]
    if parts[:1] == ["repos"]:  # an API path
        yield _slug(parts[1:], sure=True), ADDRESS
        return
    numbered = len(parts) == 2 and bool(_ISSUE.match(following))
    if len(parts) > 3 and parts[2] in _NUMBERED:
        numbered = parts[3][:1].isdigit()
    found = _slug(parts, sure=numbered)
    if found is None:
        return
    owner, name = found
    if scoped or owner.lower() in _DIRECTORIES or _FILE_ENDING.search(name):
        rank = FILE
    elif _BROWSER.fullmatch(f"{owner}/{name}"):
        rank = FILE
    elif _word(owner) and _word(name):
        rank = TWO_WORDS
    else:
        rank = LONGER_PATH if longer else PLAIN
    if numbered and not scoped and not _FILE_ENDING.search(name):
        rank = ADDRESS
    yield found, rank


def _without_emphasis(name: str, rank: int) -> list[tuple[str, int]]:
    """``name`` and its rank; when it ends with a ``_`` that may end an emphasis ("_see
    owner/repo_"), without it first, and last of all as written.

    >>> _without_emphasis("vault_", PLAIN) == [("vault", PLAIN), ("vault_", LEAST)]
    True
    >>> _without_emphasis("__init__", PLAIN) == [("__init__", PLAIN)]
    True
    """
    bare = _ended(name, "._")
    if bare in ("", name) or (name.endswith("__") and "__" in bare):
        return [(name, rank)]
    return [(bare, rank), (name, LEAST)]


def _joined(two: str) -> bool:
    """Whether a ``+`` next to a path has more characters on its other side."""
    return "+" in two and two.strip("+").isalnum()


def _in_encoded(path: str, before: str, after: str) -> bool:
    """Whether ``path`` is a piece of encoded text, by what is around it: a ``+``, or the
    ``==`` that ends it (a version follows that of ``owner/repo==1.0``)."""
    if "://" in path:  # git+https://…
        return False
    padded = after.startswith("==") and not after[2:3].isalnum()
    return padded or _joined(before) or _joined(after[:2])


def named_slugs(texts: Iterable[str], *, owners: Iterable[str] = ()) -> list[str]:
    """The ``owner/repo`` slugs ``texts`` name, each once, the surest to be a repository
    first: in a GitHub address or with an issue number; then by one of ``owners`` (those
    already known to have repositories); then a plain ``owner/repo``; then the first two
    parts of a longer path; then two plain words; last what reads like a file, a directory
    or a package scope.

    >>> named_slugs(["@babel/core@7.1 a.b/c src/a.py#L1 gh api /repos/acme/vault/pulls"])
    ['acme/vault', 'babel/core', 'src/a.py']
    """
    owners = {o.lower() for o in owners}
    found: dict[str, tuple[int, str]] = {}
    for text in map(_without_users, texts):
        passwords = [m.span(1) for m in _PASSWORD.finditer(text)]
        for m in _PATH.finditer(text):
            before = text[max(0, m.start() - 2) : m.start()]
            after = text[m.end() : m.end() + 12]
            if _ENCODED.match(m[0]) or _in_encoded(m[0], before, after):
                continue
            while passwords and passwords[0][1] <= m.start():
                passwords.pop(0)
            in_password = bool(passwords) and passwords[0][0] < m.end()
            for pair, rank in _in_path(m[0], after):
                if pair is None:
                    continue
                owner, name = pair
                if owner.lower() in owners:
                    rank = min(rank, KNOWN_OWNER)
                if in_password and rank > KNOWN_OWNER:
                    continue
                if rank == PLAIN and (after.startswith("==") or "~" in m[0]):
                    rank = LONGER_PATH
                for name, rank in _without_emphasis(name, rank):
                    slug = f"{owner}/{name}"
                    if slug.lower() not in found or rank < found[slug.lower()][0]:
                        found[slug.lower()] = (rank, slug)
    return [slug for _, slug in sorted(found.values(), key=lambda pair: pair[0])]
