# pubcheck.detectors

The detectors: what in a text a public reader may not see.

A detector is a callable `(text, ctx) -> [(category, term)]`. `ctx` carries what the
check knows about the post: `repo` (the target), `surface` (`git commit`, `gh issue
create`, `correspond send`…), `terms` (the registry’s terms for that repo) and
`private_slugs` (repos known to be private). Whitespace is normalised before a detector
runs, so a name wrapped across lines still matches; an external scanner gets the
lines too. `term` is what a local author needs to reword the text; it never
leaves the machine (the CLI prints it only with `--terms`, and the log never holds it).
A credential’s term is its pattern name, never the secret.

- `registry`: a term of an acquaint record the target’s readers may not see;
- `owner-relation`: “the operator stated”, “the owner’s preference”, “my agents”…
  (text inside double quotes, curly quotes or backticks is skipped: a quoted phrase is an
  example, not a claim);
- `private-ref`: a repo known to be private, by slug, or, posting to a public repo, by
  its bare name when that name is distinctive ([`private_repo_names()`](#pubcheck.detectors.private_repo_names); the setting
  `public_names` lists names that are public anyway), a private companion
  (`<private_owner>/_<name>`), this machine’s home folder, and the operator’s
  `private_patterns` (`ctx["private_patterns"]`, from the settings);
- `private-doc-ref`: a pointer to something only the owner can open (“see the owner
  digest”, “in the private notes”, “the internal tracker”);
- `session-link`: `claude.ai/code/session_…` (not on commits, whose session links a
  commit hook strips);
- `credential`: a credential-shaped string (`openloops.egress.find_credentials()`),
  and, when the operator sets `credential_scanner`, what that external scanner finds
  ([`scanner_credential()`](#pubcheck.detectors.scanner_credential));
- `person-profile`: a passage that describes a person: several different kinds of
  personal detail (a relative, an age, where they were born or live, school or friends,
  what they like, their name) close together. It needs no registry, so it sees somebody
  nobody recorded; one detail alone never counts ([`person_profile()`](#pubcheck.detectors.person_profile));
- `mention`: an `@login` or `@org/team` outside code, which notifies a person:
  sending it is messaging them. Only in [`UNATTENDED_DETECTORS`](#pubcheck.detectors.UNATTENDED_DETECTORS), since an attended
  author chose to notify.

A **shared** target (private, but read by others than the operator: outside collaborators,
an organisation) gets [`SHARED_DETECTORS`](#pubcheck.detectors.SHARED_DETECTORS): its readers may see the work they share, so
`owner-relation` does not run. `registry` runs on the names at least one of its readers
may not see (another client’s, say), never the target’s own organisation’s. `private-ref` still
runs in full: any other private repo, even one of the same owner, may have readers the
target’s do not (outside collaborators read one repository, not the organisation).
If the target is later made public, what was posted to it was checked only this far.

A **house** target (a private repository of one of the operator’s own organisations, with
no outside collaborator and no pending invitation) gets [`HOUSE_DETECTORS`](#pubcheck.detectors.HOUSE_DETECTORS):
`private-ref`, house-aware, credentials, and @mentions when unattended. Its readers are
members of the operator’s own organisations (`ctx["house_owners"]`, given with the call): a
reference to the operator’s own private work, a session link, a private document or path
tells them only that it exists. So in a house post `private-ref` does not apply
`private_patterns` nor this machine’s paths, applies the companion pattern only when
`private_owner` is not a house owner, and flags a private repository only when its owner
is not a house owner (a client’s private work is not the house’s to read). A credential
still grants access and a mention still notifies a person.

```pycon
>>> findings(["As the owner asked, we fixed it"], {})
[('owner-relation', 'the owner asked')]
>>> findings(["ping @octocat about it"], {}, detectors=UNATTENDED_DETECTORS)
[('mention', '@octocat')]
>>> findings(["write to me@example.org or see `@octocat`"], {}, detectors=UNATTENDED_DETECTORS)
[]
```

### Module Attributes

| [`MIN_BARE_NAME_LEN`](#pubcheck.detectors.MIN_BARE_NAME_LEN)    | A private repo's bare name (no owner) shorter than this is too likely to be a word.                                                                                                                                                         |
|-----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`PRIVATE_DOC`](#pubcheck.detectors.PRIVATE_DOC)          | A public text that sends its reader to something only the owner can open.                                                                                                                                                                   |
| [`PROFILE_SIGNALS`](#pubcheck.detectors.PROFILE_SIGNALS)      | The kinds of detail a description of a person is made of.                                                                                                                                                                                   |
| [`PROFILE_KINDS`](#pubcheck.detectors.PROFILE_KINDS)        | How many kinds of detail, within how many characters, make a description.                                                                                                                                                                   |
| [`SCANNER_ARGS`](#pubcheck.detectors.SCANNER_ARGS)         | The arguments of a gitleaks-compatible scanner's `stdin` command (betterleaks 1.x and gitleaks 8 share them): a JSON report on stdout, the secret redacted, exit 0 on a find.                                                               |
| [`SCANNER_ENV_DROPPED`](#pubcheck.detectors.SCANNER_ENV_DROPPED)  | Environment variables that would switch a scanner's live validation on; never passed.                                                                                                                                                       |
| [`SCANNER_TIMEOUT`](#pubcheck.detectors.SCANNER_TIMEOUT)      | Seconds the scanner may take, within what is left of the check's budget.                                                                                                                                                                    |
| [`DETECTORS`](#pubcheck.detectors.DETECTORS)            | the seam is this tuple.                                                                                                                                                                                                                     |
| [`UNATTENDED_DETECTORS`](#pubcheck.detectors.UNATTENDED_DETECTORS) | nobody chose to notify that person.                                                                                                                                                                                                         |
| [`SHARED_DETECTORS`](#pubcheck.detectors.SHARED_DETECTORS)     | what such readers may not see.                                                                                                                                                                                                              |
| [`HOUSE_DETECTORS`](#pubcheck.detectors.HOUSE_DETECTORS)      | For a house target (private, read only by members of the operator's own organisations): they may see references to the operator's own private work, not another owner's private repository (`private_ref` is house-aware) nor a credential. |

### Functions

| [`credential`](#pubcheck.detectors.credential)(text, ctx)                    | Credential-shaped strings, named by pattern; the secret itself is never returned.                      |
|-------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| [`dictionary_words`](#pubcheck.detectors.dictionary_words)()                       | Lowercased words of the system dictionary; empty when the machine has none.                            |
| [`findings`](#pubcheck.detectors.findings)(texts, ctx, \*[, detectors])    | `[(category, term)]`, each once, found by `detectors` in any of `texts`.                               |
| [`is_common`](#pubcheck.detectors.is_common)(word)                          | A stop word or a dictionary word (any case).                                                           |
| [`is_scanner_finding`](#pubcheck.detectors.is_scanner_finding)(finding)              | True for a credential an external scanner found (its term is `<scanner>:<rule>`).                      |
| [`mention`](#pubcheck.detectors.mention)(text, ctx)                       | `@login` and `@org/team` outside code spans and blocks: each notifies someone.                         |
| [`names_term`](#pubcheck.detectors.names_term)(text, term)                   | Whether `text` has `term` as [`registry()`](#pubcheck.detectors.registry) looks for it. |
| [`owner_relation`](#pubcheck.detectors.owner_relation)(text, ctx)                | Phrases that relay the owner's own preferences, corrections or relations.                              |
| [`person_profile`](#pubcheck.detectors.person_profile)(text, ctx)                | A passage or a record that describes a person: several kinds of detail close together.                 |
| [`private_doc_ref`](#pubcheck.detectors.private_doc_ref)(text, ctx)               | References to a private artefact: "see the owner digest", "in the private notes".                      |
| [`private_ref`](#pubcheck.detectors.private_ref)(text, ctx)                   | Private repos, companions, the operator's private patterns and this machine's paths.                   |
| [`private_repo_names`](#pubcheck.detectors.private_repo_names)(private_slugs[, ...]) | Bare names of private repos distinctive enough to flag without their owner.                            |
| [`registry`](#pubcheck.detectors.registry)(text, ctx)                      | The registry's terms for this repo (`ctx["terms"]`) found in the text.                                 |
| [`scanner_credential`](#pubcheck.detectors.scanner_credential)(text, ctx)            | What an external secret scanner finds, named `<scanner>:<rule id>`.                                    |
| [`session_link`](#pubcheck.detectors.session_link)(text, ctx)                  | Claude session links (not on commits, whose session links a commit hook strips).                       |

### Exceptions

| [`ScannerUnavailable`](#pubcheck.detectors.ScannerUnavailable)   | A configured scanner did not run; an unattended check must not pass without it.   |
|-----------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### pubcheck.detectors.DETECTORS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)], ...]* *= (<function registry>, <function owner_relation>, <function private_ref>, <function private_doc_ref>, <function person_profile>, <function session_link>, <function credential>, <function scanner_credential>)*

the seam is this tuple.

* **Type:**
  The detectors for an attended writer (a Claude Code session)

### pubcheck.detectors.HOUSE_DETECTORS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)], ...]* *= (<function private_ref>, <function credential>, <function scanner_credential>)*

For a house target (private, read only by members of the operator’s own organisations):
they may see references to the operator’s own private work, not another owner’s private
repository (`private_ref` is house-aware) nor a credential.

### pubcheck.detectors.MIN_BARE_NAME_LEN *= 5*

A private repo’s bare name (no owner) shorter than this is too likely to be a word.

### pubcheck.detectors.PRIVATE_DOC *= [re.compile("\\\\b(?:the )?(?:owner|operator)['’]?s? (?:private |internal )?(?:digests?|notes|trackers?|docs?|documents?|memos?|handoffs?|ledgers?|reports?|journals?|planning|backlog)\\\\b", re.IGNORECASE), re.compile('\\\\b(?:the |our |my )?(?:private|internal|confidential) (?:digests?|notes|trackers?|docs?|documents?|memos?|handoffs?|ledgers?|reports?|journals?|planning|backlog)\\\\b', re.IGNORECASE), re.compile('\\\\b(?:the |our |my )?(?:private|internal) (?:issue )?(?:tracker|repo|channel)\\\\b', re.IGNORECASE), re.compile('\\\\b(?:the )?(?:owner|operator) (?:digests?|notes|trackers?|docs?|documents?|memos?|handoffs?|ledgers?|reports?|journals?|planning|backlog)\\\\b', re.IGNORECASE)]*

A public text that sends its reader to something only the owner can open.

### pubcheck.detectors.PROFILE_KINDS *= 4*

How many kinds of detail, within how many characters, make a description. With no age, or
with fields of a record among them, one more is asked for: a maintainer’s own “about me” has a home, a family, a dog.

### pubcheck.detectors.PROFILE_SIGNALS *= {'age': re.compile('\\\\b(?:\\\\d{1,2}|[a-z]+teen|five|six|seven|eight|nine|ten|eleven|twelve)(?![%.]?\\\\d|%)[- ]years?[- ]olds?\\\\b|\\\\b(?:aged|(?:he|she)(?:[\\'’]s| is| was)|(?:he|she) turn(?:s|ed)) (?:\\\\d{1,2}|[a-z]+teen|fiv, re.IGNORECASE), 'circle': re.compile('\\\\b(?:best friends?|(?:my|his|her|(?-i:[A-Z][a-z]+)[\\'’]s|the (?:child|kid|girl|boy|student|learner)[\\'’]s) (?:\\\\w+ )?(?:friends?|school|classmates?|teacher|cat|dog)|goes to (?:\\\\w+ )?school)\\\\b|(?P<, re.IGNORECASE), 'name': re.compile('\\\\b(?:(?:his|her|my|whose) (?:\\\\w+ )?(?:first |full |last |nick)?names? (?:is|are)|(?:he|she)(?:[\\'’]s| is| was) (?:called|named)|(?:my|his|her|(?-i:[A-Z][a-z]+)[\\'’]s|the (?:child|kid|girl|boy|stude, re.IGNORECASE), 'place': re.compile('\\\\b(?:born (?:in|on|at)|grew up in|(?:(?:he|she)|family|who) (?:\\\\w+ )?live[sd]? (?:in|near|with)|(?-i:[A-Z][a-z]+)(?:, (?:\\\\d{1,2}|[a-z]+teen|five|six|seven|eight|nine|ten|eleven|twelve)(?![%.]?\\\\d|, re.IGNORECASE), 'relative': re.compile('\\\\b(?:my|his|her|(?-i:[A-Z][a-z]+)[\\'’]s|the (?:child|kid|girl|boy|student|learner)[\\'’]s) (?:\\\\w+ )?(?:(?:grand|step)?(?:father|mother|son|daughter|dad|mum|mom|parents?)|sisters?|brothers?|siblings?, re.IGNORECASE), 'taste': re.compile('\\\\b(?:(?:(?:he|she)|(?-i:[A-Z][a-z]+)) (?:\\\\w+ )?(?:loves?|likes?|enjoys?|hates?|plays|practi[cs]es)|(?:his|her) (?:favou?rite|hobb(?:y|ies)|interests?|passions?))\\\\b|(?P<key>)(?<![\\\\w.])["\\']?(?:lik, re.IGNORECASE)}*

The kinds of detail a description of a person is made of. Each counts once. “They” and “we”
are left out: in documentation they are files, tools and maintainers.

### pubcheck.detectors.SCANNER_ARGS *= ('stdin', '--report-format', 'json', '--report-path', '-', '--no-banner', '--redact', '--exit-code', '0')*

The arguments of a gitleaks-compatible scanner’s `stdin` command (betterleaks 1.x and
gitleaks 8 share them): a JSON report on stdout, the secret redacted, exit 0 on a find.
Never a validation flag: checking whether a credential is live sends it to its vendor.

### pubcheck.detectors.SCANNER_ENV_DROPPED *= ('BETTERLEAKS_VALIDATE', 'BETTERLEAKS_ANALYZE')*

Environment variables that would switch a scanner’s live validation on; never passed.

### pubcheck.detectors.SCANNER_TIMEOUT *= 5.0*

Seconds the scanner may take, within what is left of the check’s budget.

### pubcheck.detectors.SHARED_DETECTORS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)], ...]* *= (<function registry>, <function private_ref>, <function private_doc_ref>, <function session_link>, <function credential>, <function scanner_credential>)*

what such readers may
not see. Their relations to the operator are theirs to read, and so are their own names,
which `ctx["terms"]` leaves out ([`pubcheck.sources.audience_vocabulary()`](pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)).

* **Type:**
  For a shared target (private, read by others than the operator)

### *exception* pubcheck.detectors.ScannerUnavailable

Bases: [`RuntimeError`](https://docs.python.org/3/builtins/exceptions.html#RuntimeError)

A configured scanner did not run; an unattended check must not pass without it.

### pubcheck.detectors.UNATTENDED_DETECTORS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Callable](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)], [list](https://docs.python.org/3/builtins/stdtypes.html#list)], ...]* *= (<function registry>, <function owner_relation>, <function private_ref>, <function private_doc_ref>, <function person_profile>, <function session_link>, <function credential>, <function scanner_credential>, <function mention>)*

nobody chose to notify that person.

* **Type:**
  An unattended writer also holds every @mention

### pubcheck.detectors.credential(text, ctx)

Credential-shaped strings, named by pattern; the secret itself is never returned.

### pubcheck.detectors.dictionary_words()

Lowercased words of the system dictionary; empty when the machine has none.

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)

### pubcheck.detectors.findings(texts, ctx, \*, detectors=(<function registry>, <function owner_relation>, <function private_ref>, <function private_doc_ref>, <function person_profile>, <function session_link>, <function credential>, <function scanner_credential>))

`[(category, term)]`, each once, found by `detectors` in any of `texts`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.detectors.is_common(word)

A stop word or a dictionary word (any case).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.detectors.is_scanner_finding(finding)

True for a credential an external scanner found (its term is `<scanner>:<rule>`).

The built-in patterns name their findings without a colon, and only they are known
to [`pubcheck.hold.redact()`](pubcheck.hold.html.md#pubcheck.hold.redact).

```pycon
>>> is_scanner_finding(("credential", "betterleaks:slack-webhook-url"))
True
>>> is_scanner_finding(("credential", "github_token"))
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.detectors.mention(text, ctx)

`@login` and `@org/team` outside code spans and blocks: each notifies someone.

### pubcheck.detectors.names_term(text, term)

Whether `text` has `term` as [`registry()`](#pubcheck.detectors.registry) looks for it.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.detectors.owner_relation(text, ctx)

Phrases that relay the owner’s own preferences, corrections or relations.

### pubcheck.detectors.person_profile(text, ctx)

A passage or a record that describes a person: several kinds of detail close together.

The term names the kinds, never the words found: they are the personal data. It reads
English only, and a person called “they” is not seen.

```pycon
>>> person_profile("Her name is Ada. She is 9 years old, was born in Ulm with her "
...     "brother, and she loves chess.", {})
[('person-profile', 'a description of a person (age, name, place, relative, taste)')]
>>> person_profile("Her brother is 9 years old.", {})
[]
```

### pubcheck.detectors.private_doc_ref(text, ctx)

References to a private artefact: “see the owner digest”, “in the private notes”.

### pubcheck.detectors.private_ref(text, ctx)

Private repos, companions, the operator’s private patterns and this machine’s paths.

In a house post (`ctx["audience"] == "house"`) only what is not the house’s own:
another owner’s private repository, and companions when `private_owner` is not a
house owner.

```pycon
>>> ctx = {"audience": "house", "private_owner": "octo", "private_patterns": [r"work/x"],
...        "private_slugs": ["acme/ledger", "clientco/merger"],
...        "house_owners": ["acme", "octo"]}
>>> private_ref("acme/ledger, octo/_notes, work/x and clientco/merger", ctx)
[('private-ref', 'clientco/merger')]
```

### pubcheck.detectors.private_repo_names(private_slugs, public_slugs=(), `*`, target='', public_names=())

Bare names of private repos distinctive enough to flag without their owner.

A name counts (a leading `_` stripped) when it is at least [`MIN_BARE_NAME_LEN`](#pubcheck.detectors.MIN_BARE_NAME_LEN)
long; is not made of words (each `_`/`-` part a dictionary or stop word, possibly
inflected, or two letters or fewer: `media_player`, `hailing`); is not also the
name of a known public repo, of the target, or in `public_names` (a product or
package name that is public although its repo is not); and is not part of the
target’s owner (an organisation named after its product). With no dictionary on the
machine nothing can be told apart from a word, so no name counts (see the tests).

### pubcheck.detectors.registry(text, ctx)

The registry’s terms for this repo (`ctx["terms"]`) found in the text.

An organisation or a project may be named like the operator’s own GitHub login: that
term is not looked for in the name of a repository of theirs that is known to exist
(`ctx["own_repositories"]`), alone or in its GitHub address.

```pycon
>>> ctx = {"terms": ["Octo"], "own_repositories": ["octo/app"]}
>>> [registry(t, ctx) for t in ("see octo/app#2.", "https://github.com/octo/app.git")]
[[], []]
>>> [bool(registry(t, ctx)) for t in ("the Octo launch", "octo/wren", "octo/app2",
...     "clients/octo/app", "https://gitlab.com/octo/app", "octo/app.xlsx")]
[True, True, True, True, True, True]
```

### pubcheck.detectors.scanner_credential(text, ctx)

What an external secret scanner finds, named `<scanner>:<rule id>`.

Off unless the operator sets `credential_scanner` (`betterleaks` is the one
weighed in thorwhalen/pubcheck#3; any gitleaks-compatible `stdin` command works,
with `credential_scanner_args` for another argument list). It adds the long tail of
vendor formats to the built-in [`credential()`](#pubcheck.detectors.credential), which stays.

It runs once per check, over every text of the post together (`whole_batch`), by line
and on one line without the lines an allow comment excuses. The text goes on
stdin, never in argv; the report is redacted; validation is never asked for; the
scanner runs from a neutral folder, so a repo’s own scanner config is not read, and
only from an absolute path outside the current folder.

A scanner that is missing, fails or runs out of time is a gap, logged every time. An
attended check carries on with the built-in patterns (and says so once on stderr);
an **unattended** one raises [`ScannerUnavailable`](#pubcheck.detectors.ScannerUnavailable), so the check is
`unavailable` and the text is held, as any other lookup that cannot be made.

```pycon
>>> scanner_credential("AKIA...", {})  # no scanner configured
[]
```

### pubcheck.detectors.session_link(text, ctx)

Claude session links (not on commits, whose session links a commit hook strips).
