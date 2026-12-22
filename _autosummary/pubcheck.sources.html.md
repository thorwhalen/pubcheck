# pubcheck.sources

What the check looks up: a repo’s visibility, the acquaint registry, private companions.

**Visibility** comes from a visibility cache shared with other tools on the machine
(`~/.cache/priv/repo_visibility/<sanitized remote>.json`, `$PRIV_VISIBILITY_CACHE_DIR`,
24 h; one JSON file per remote: `remote`, `slug`, `is_private`, `checked_at`). Every
fresh entry is read, whatever its remote spelling. A miss asks `gh repo view` and records
the answer in the same format. Unknown (offline, no `gh`, no such repo) is `None`,
which the check treats as public. An unattended check also asks about the repositories
its text names and the cache does not know ([`look_up_named()`](#pubcheck.sources.look_up_named)), so that one nobody
worked in on this machine is not published by its name.

**Readership** ([`repo_readership()`](#pubcheck.sources.repo_readership)) is one fresh GraphQL call, never cached: a
repository’s visibility, whether an organisation owns it, and how many outside
collaborators it has. correspond’s `before_send` asks it before treating a target as a
house target; any doubt is `None`, and the target is then checked as shared.

**The registry** is acquaint’s Do-not-identify vocabulary for a public audience
(`acquaint disclosure --audience '{"scope": "public"}' --json`), cached an hour in
`~/.cache/public-text-guard/` (`term` and `entity` only, mode 0600). A stale cache
serves when acquaint cannot be asked. `$PUBLIC_TEXT_GUARD_VOCAB_FILE` names a JSON list
to use instead, whatever the audience (tests).

For a shared target the same question is asked about its own readers
([`audience_vocabulary()`](#pubcheck.sources.audience_vocabulary)), fresh each time.

```pycon
>>> parse_slug("git@github.com:octo/app.git")
'octo/app'
>>> terms_for([{"term": "Ada Quill", "entity": "person:a"}, {"term": "AQ", "entity": "person:a"}], "o/r")
['Ada Quill']
```

### Module Attributes

| [`NAMED_LOOKUPS`](#pubcheck.sources.NAMED_LOOKUPS)        | The most lookups one check makes for the repositories its text names, and their seconds.                                            |
|-----------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| [`NAMED_ROUNDS`](#pubcheck.sources.NAMED_ROUNDS)         | How many times its limit a lookup may ask in all, when what it finds is public.                                                     |
| [`READERSHIP_QUERY`](#pubcheck.sources.READERSHIP_QUERY)     | the name GitHub answers for (a transferred or renamed repository is followed to its new name), visibility, organisation, outsiders. |
| [`READERSHIP_TRIES`](#pubcheck.sources.READERSHIP_TRIES)     | Tries of the readership lookup (a second only when the first returned no JSON).                                                     |
| [`READERSHIP_PAUSE`](#pubcheck.sources.READERSHIP_PAUSE)     | Seconds between two tries of the readership lookup.                                                                                 |
| [`MAX_READERSHIP_PAUSE`](#pubcheck.sources.MAX_READERSHIP_PAUSE) | a write is waiting.                                                                                                                 |

### Functions

| [`audience_vocabulary`](#pubcheck.sources.audience_vocabulary)(audience, \*, budget[, named])   | `(rows, available)`: the names that at least one of `audience`'s readers may not see.                                                                                                                          |
|-------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`cache_key`](#pubcheck.sources.cache_key)(remote_url)                                | The cache's file name for a remote.                                                                                                                                                                            |
| [`cached_visibility`](#pubcheck.sources.cached_visibility)(\*[, now, directory])              | `{slug (lowercase): is_private}` from every fresh entry of the shared visibility cache; a damaged file is passed over.                                                                                         |
| [`companion_exists`](#pubcheck.sources.companion_exists)(slug, cache, \*, budget)            | Whether `slug` exists (remembered a day); `None` when it cannot be asked.                                                                                                                                      |
| [`gh_repo_view`](#pubcheck.sources.gh_repo_view)(slug, \*, budget)                       | `True` private, `False` public, `"missing"` no such repo, `None` unknown.                                                                                                                                      |
| [`look_up_named`](#pubcheck.sources.look_up_named)(texts, cache, \*, budget[, ...])       | `(private, unanswered)`: the private repositories `texts` name that `cache` does not know, and how many could not be asked about.                                                                              |
| [`lookup_visibility`](#pubcheck.sources.lookup_visibility)(slug, cache, \*, budget[, ...])    | `True` private, `False` public, `None` unknown (does not exist, or offline).                                                                                                                                   |
| [`origin`](#pubcheck.sources.origin)(directory, \*, budget)                        | `(slug, remote url)` of `directory`'s `origin`, or `(None, None)`.                                                                                                                                             |
| [`own_logins`](#pubcheck.sources.own_logins)(audience)                                 | The operator's GitHub logins among the readers of `audience`.                                                                                                                                                  |
| [`own_repositories`](#pubcheck.sources.own_repositories)(audience, cache, target)            | The repositories of the operator ([`own_logins()`](#pubcheck.sources.own_logins)) that are known to exist: the `target`, those of the visibility `cache`, and the public ones looked up lately. |
| [`parse_slug`](#pubcheck.sources.parse_slug)(remote_url)                               | `owner/repo` from a github.com remote URL, else `None`.                                                                                                                                                        |
| [`repo_readership`](#pubcheck.sources.repo_readership)(slug, \*, budget[, tries, pause])    | Who may read `slug`, fresh from GitHub: `{name_with_owner, visibility, in_organization, outside_collaborators}`.                                                                                               |
| [`terms_for`](#pubcheck.sources.terms_for)(vocab, repo)                               | The terms to scan for when posting to `repo`.                                                                                                                                                                  |
| [`vocabulary`](#pubcheck.sources.vocabulary)(\*, budget)                               | `(rows, available)`: acquaint's public-audience vocabulary `[{term, entity}]`, cached `VOCAB_TTL`.                                                                                                             |
| [`without_own_organisations`](#pubcheck.sources.without_own_organisations)(rows, audience, \*, ...)   | `rows` (of [`audience_vocabulary()`](#pubcheck.sources.audience_vocabulary)) without the names of the operator's own organisations: those whose GitHub `logins` they declared (`own_organisations`).     |
| [`write_visibility`](#pubcheck.sources.write_visibility)(slug, is_private[, remote])         | Record a verdict in the shared cache's format.                                                                                                                                                                 |

### pubcheck.sources.MAX_READERSHIP_PAUSE *= 0.5*

a write is waiting.

* **Type:**
  The longest pause between two tries, whatever a caller asks

### pubcheck.sources.NAMED_LOOKUPS *= 5*

The most lookups one check makes for the repositories its text names, and their seconds.

### pubcheck.sources.NAMED_ROUNDS *= 4*

How many times its limit a lookup may ask in all, when what it finds is public.

### pubcheck.sources.READERSHIP_PAUSE *= 0.25*

Seconds between two tries of the readership lookup.

### pubcheck.sources.READERSHIP_QUERY *= 'query($o:String!,$n:String!){repository(owner:$o,name:$n){nameWithOwner visibility isInOrganization collaborators(affiliation:OUTSIDE){totalCount}}}'*

the name GitHub answers for (a
transferred or renamed repository is followed to its new name), visibility,
organisation, outsiders.

* **Type:**
  One GraphQL query for what makes a house target

### pubcheck.sources.READERSHIP_TRIES *= 2*

Tries of the readership lookup (a second only when the first returned no JSON).

### pubcheck.sources.audience_vocabulary(audience, \*, budget, named=<function <lambda>>)

`(rows, available)`: the names that at least one of `audience`’s readers may not see.

`audience` is the record [`pubcheck.correspond.disclosure_audience()`](pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience) makes of a
correspond `Audience`, which acquaint judges: each listed reader by their own
clearance, the readers it cannot list as strangers or at their organisation’s recorded
clearance. Any other mapping (one that does not say `readers_know_each_other`, such
as an `Audience` as correspond writes it) has not been checked for readers nobody
could list, so it is judged as read by strangers too. `None` means the readers are
unknown: every name a public reader may not see is withheld ([`vocabulary()`](#pubcheck.sources.vocabulary)).

With `audience["readers_know_each_other"]` true, the listed readers’ own names are
left out (they are who the post is written to), except for a record sealed from a
person acquaint can name, a reader or not: the seal may hold for a reader it could not
match to that person. Without it a reader’s name is withheld from the others. It is the
operator’s post, so the handle of a reader marked `is_self` is always left out as a
person’s name, and so is the record acquaint says that address belongs to (never one
that only shares the handle). acquaint is asked whose address it is only when
`named(term)` says that the text has another term of a record with that handle.

An answer about an audience is asked fresh and never cached: tiers and seals change, and
a copy made for other readers, even the public one, may lack a name sealed from one of
these. So when acquaint cannot answer, knows no record at all, or could not read one of
them, `available` is False; in the last case the rows it did give are still returned.

### pubcheck.sources.cache_key(remote_url)

The cache’s file name for a remote.

### pubcheck.sources.cached_visibility(`*`, now=None, directory=None)

`{slug (lowercase): is_private}` from every fresh entry of the shared visibility
cache; a damaged file is passed over.

### pubcheck.sources.companion_exists(slug, cache, `*`, budget)

Whether `slug` exists (remembered a day); `None` when it cannot be asked.

### pubcheck.sources.gh_repo_view(slug, `*`, budget)

`True` private, `False` public, `"missing"` no such repo, `None` unknown.

### pubcheck.sources.look_up_named(texts, cache, `*`, budget, owners=(), skip_owners=(), target=None, limit=5, seconds=4.0, reserve=0.0)

`(private, unanswered)`: the private repositories `texts` name that `cache`
does not know, and how many could not be asked about.

At most `limit` are looked up ([`named_slugs()`](pubcheck.named.html.md#pubcheck.named.named_slugs)’ first), not
counting those that prove public (a list of requirements would take every place), nor
more than [`NAMED_ROUNDS`](#pubcheck.sources.NAMED_ROUNDS) times that in all; [`NAMED_LOOKUPS`](#pubcheck.sources.NAMED_LOOKUPS) at a time, within
`seconds` and leaving `reserve` seconds of
`budget` for what comes after. Neither `target` nor those of `skip_owners` are
asked about, and a text with a credential in it (held for that) is not read at all. A
former name of `target`, which GitHub answers for with the target, is not private.

The answers are for the caller: neither `cache` nor the visibility cache on disk
learns them, or a text could change what other checks do (a private one would excuse a
later post *to* it from being scanned, a public one would free the bare name of the
operator’s own private repository). They are remembered apart: a public one for a day, one
GitHub does not show this account for an hour (another account may see it). A private one is
asked about again each time, since it may have been opened; what is remembered serves
when there is no answer.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### pubcheck.sources.lookup_visibility(slug, cache, `*`, budget, remote=None)

`True` private, `False` public, `None` unknown (does not exist, or offline).

### pubcheck.sources.origin(directory, `*`, budget)

`(slug, remote url)` of `directory`’s `origin`, or `(None, None)`.

### pubcheck.sources.own_logins(audience)

The operator’s GitHub logins among the readers of `audience`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### pubcheck.sources.own_repositories(audience, cache, target)

The repositories of the operator ([`own_logins()`](#pubcheck.sources.own_logins)) that are known to exist: the
`target`, those of the visibility `cache`, and the public ones looked up lately.

### pubcheck.sources.parse_slug(remote_url)

`owner/repo` from a github.com remote URL, else `None`.

### pubcheck.sources.repo_readership(slug, `*`, budget, tries=2, pause=0.25)

Who may read `slug`, fresh from GitHub:
`{name_with_owner, visibility, in_organization, outside_collaborators}`.

`name_with_owner` is the repository GitHub answered for, which differs from `slug`
when it followed a transfer or a rename. `None` when it cannot be known: no `gh`, a
call out of time, an answer with `errors` (`collaborators` is null and FORBIDDEN
when the account may not count them), a failed exit, or a missing fact. Only a call
that returned no JSON at all (a transport failure) is tried again, up to `tries` in
all, `pause` seconds apart (at most `MAX_READERSHIP_PAUSE`): every other answer
would be the same again.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.sources.terms_for(vocab, repo)

The terms to scan for when posting to `repo`.

An org record that the target’s owner names is the target itself: all its terms go. A
person’s term equal to the owner goes alone. Short terms and common lowercase words go.

### pubcheck.sources.vocabulary(`*`, budget)

`(rows, available)`: acquaint’s public-audience vocabulary `[{term, entity}]`, cached `VOCAB_TTL`.

When acquaint cannot answer, or could not read one of its records, a copy up to
`VOCAB_MAX_AGE` old serves (with the names acquaint did give). `available`
is False when there is nothing usable: no answer, no copy young enough, or an empty
vocabulary (records not synced to this machine check no name at all). It is False too
when a record could not be read and no copy serves; the names acquaint did give are
still returned.

### pubcheck.sources.without_own_organisations(rows, audience, `*`, logins, texts, budget)

`rows` (of [`audience_vocabulary()`](#pubcheck.sources.audience_vocabulary)) without the names of the operator’s own
organisations: those whose GitHub `logins` they declared (`own_organisations`).

This lets names out, so all of it must be said, and nothing assumed:

- everybody who reads the post is listed, and acquaint has a record of each: an email
  or a direct message, or a GitHub repository whose readers correspond could list.
  Never a group or a channel, whose members nobody lists;
- acquaint read all its records, and says that the login is that one record’s, that
  the record is not labelled red, and that nothing is sealed in it;
- `texts` name no repository of that organisation, under any of its names, but the
  one the post goes to: its name could be private.

Only names go: an email address or a number in the record is still withheld.

acquaint is asked only when `texts` have a name of a declared organisation, and last:
without an answer in what is left of `budget`, the names stay.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### pubcheck.sources.write_visibility(slug, is_private, remote=None)

Record a verdict in the shared cache’s format.
