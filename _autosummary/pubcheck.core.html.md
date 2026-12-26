# pubcheck.core

The check: is this text fit for the repo it is about to be published to?

[`check()`](#pubcheck.core.check) is the one entry point every writer calls (the Claude Code hook through the
CLI, correspond’s `before_send`, hatchway through the CLI). It answers a [`Verdict`](#pubcheck.core.Verdict):

- `pass`: a private target (nothing is scanned), or nothing found;
- `flag`: a detector found something; the text must not be published as is;
- `unavailable`: the check could not be made. For an **unattended** writer (nobody
  reads the post before it goes out) that is a missing registry, a lookup out of time, or
  any error; such a writer must hold the text, never post it. An attended writer proceeds
  without the registry (the gap is logged), and only an error makes the check unavailable;
- `override`: found something, but the author gave a reason to publish anyway (the
  hook’s `# public-text-ok: <reason>`); logged with the reason.

An unknown visibility (offline, no `gh`, no such repo, no repo named) is public.

A **shared** target is private but read by people other than the operator (a private
repository with outside collaborators, an organisation’s repository): `shared=True`
checks it with [`SHARED_DETECTORS`](pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS), which leave out what such
readers are meant to see (the operator’s relation to them) and keep what they are not
(credentials, session links, the operator’s other private work and paths, @mentions when
unattended, and names of people and organisations that one of them may not see). Which
names depends on who reads: `audience` says so, and without it the readers are unknown
and every name a public reader may not see is withheld, except the target’s own
organisation’s.

```pycon
>>> check("the owner asked; ping @octocat", repo="o/r", shared=True, unattended=False, log=False).decision
'pass'
>>> check("token ghp_" + "A1" * 18, repo="o/r", shared=True, unattended=False, log=False).categories
['credential']
```

A **house** target is private and read only by members of the operator’s own
organisations: `house=True` checks it as a shared one, but with
[`HOUSE_DETECTORS`](pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS) (another owner’s private repositories,
credentials, and @mentions when unattended), since its readers may see references to the
operator’s own private work (`house_owners`, passed with the call, names whose).

```pycon
>>> check("details are in the private notes", repo="o/r", house=True, log=False).decision
'pass'
```

```pycon
>>> v = check("A neutral release note.", repo="o/r", public=True, log=False)
>>> v.decision, v.exit_code
('pass', 0)
>>> v = check("As the owner asked, we fixed it.", repo="o/r", public=True, log=False)
>>> v.decision, v.categories, v.exit_code
('flag', ['owner-relation'], 1)
>>> check("the owner asked", repo="o/r", public=False, log=False).decision
'pass'
```

### Module Attributes

| [`HINTS`](#pubcheck.core.HINTS)   | One line per category, for the author who has to reword.   |
|----------------------------------------------------------|------------------------------------------------------------|

### Functions

| [`check`](#pubcheck.core.check)(text, \*[, repo, title, more, ...])      | Check `text` (and `title`) for publication to `repo`; never raises.                                                                                  |
|-------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`destination`](#pubcheck.core.destination)(repo, cache, \*, budget[, config]) | Where the private context goes: the repo's private companion, else `private_issues`.                                                                 |
| [`detector_context`](#pubcheck.core.detector_context)(repo, \*, conf, cache, vocab) | What the detectors know of a post to the public repository `repo`: from the settings `conf`, the visibility `cache` and the registry's rows `vocab`. |

### Classes

| [`Verdict`](#pubcheck.core.Verdict)(decision[, repo, visibility, ...])   | What the check decided about one text, and why; `to_json()` never holds the text.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|

### pubcheck.core.HINTS *= {'credential': 'carries a credential-shaped string (a token, a key, a password in a URL)', 'mention': '@mentions someone, which notifies them: posting it is messaging them', 'owner-relation': 'relays the owner\\'s own preferences, corrections or relations ("the operator stated", "my agents")', 'person-profile': 'describes a real person in detail (family, age, home, tastes): invent one instead', 'private-doc-ref': 'points a reader at a private document (a digest, notes, a tracker) they cannot open', 'private-ref': 'points at a private repo, working folder or local path', 'registry': "names a person or org from the owner's acquaint records that its readers may not see", 'session-link': 'carries a Claude session link (strip it)'}*

One line per category, for the author who has to reword.

### *class* pubcheck.core.Verdict(decision, repo='', visibility='unknown', findings=list(), registry='skipped', unattended=False, destination=None, reason=None, text_hash='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the check decided about one text, and why; [`to_json()`](#pubcheck.core.Verdict.to_json) never holds the text.

#### *property* categories *: [list](https://docs.python.org/3/builtins/stdtypes.html#list)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

The categories found, sorted, each once.

#### *property* exit_code *: [int](https://docs.python.org/3/builtins/functions.html#int)*

0 pass (or override), 1 flag, 2 unavailable.

#### explain()

For the author: what was found, by category, and where the private context goes.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* held *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether a writer must hold the text instead of publishing it.

#### to_json(`*`, terms=False)

The verdict as JSON: categories, never the text; the matched terms only on request.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.core.check(text, `*`, repo=None, title=None, more=(), unattended=False, public=None, shared=False, house=False, house_owners=(), audience=None, surface='text', override=None, repo_dir=None, detectors=None, budget=None, writer='pubcheck', log=True, context=None, named_private=None)

Check `text` (and `title`) for publication to `repo`; never raises.

`more` are other strings published with it (labels, a category, file names, the
people a post notifies as `@login`). `public` skips the visibility lookup when the
caller already knows (correspond’s audience). `shared` says the target is private
but read by others than the operator (it implies a known, non-public visibility):
[`SHARED_DETECTORS`](pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS) run. `audience` says who its readers
are, as [`pubcheck.correspond.disclosure_audience()`](pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience) writes them (see
[`audience_vocabulary()`](pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)): the names one of them may not see are
withheld. Without it the readers are unknown, and the names withheld are those a public
reader may not see. It is ignored unless `shared`, and for a `house`.
`house` says the target is private and read only by members of the operator’s own
organisations (the caller has made sure of it, as correspond’s `before_send` does):
it is checked as `shared` is (and implies it), but with
[`HOUSE_DETECTORS`](pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS) (no names, so no registry is needed), and
the verdict’s visibility is `"house"`. `house_owners` are the owners whose private repositories a house post
may name (the caller’s, which made it a house; none by default, so a house check
with no owners excuses no repository). `public` with `shared` or `house` is a
`ValueError`. `repo_dir` names a checkout whose
`origin` is the target when `repo` is not given. `detectors` defaults by
`unattended`. `override` is ignored when `unattended`: nobody is there to give a
reason. `context` adds fields to the log event (a session id, a tool name), never text.

An unattended check asks GitHub for the visibility instead of trusting a cached
“private” (a repo made public today must not pass unscanned), asks about the
repositories the text names that this machine never looked up (a few, see
[`look_up_named()`](pubcheck.sources.html.md#pubcheck.sources.look_up_named); a caller that has asked already, as
[`pubcheck.diff`](pubcheck.diff.html.md#module-pubcheck.diff) does once for a whole change, passes the private ones as
`named_private` and nothing is asked), and holds a text longer than `MAX_TEXT` as
unavailable.

* **Return type:**
  [`Verdict`](#pubcheck.core.Verdict)

### pubcheck.core.destination(repo, cache, `*`, budget, config=None)

Where the private context goes: the repo’s private companion, else `private_issues`.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.core.detector_context(repo, `*`, conf, cache, vocab)

What the detectors know of a post to the public repository `repo`: from the settings
`conf`, the visibility `cache` and the registry’s rows `vocab`.

```pycon
>>> ctx = detector_context("o/r", conf=settings(), cache={"o/x": True}, vocab=[])
>>> ctx["private_slugs"], ctx["audience"], ctx["terms"]
(['o/x'], 'public', [])
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)
