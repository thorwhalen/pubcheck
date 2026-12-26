# pubcheck

pubcheck: one publication check for every writer.

Is this text fit for the repository it is about to be published to? A private target
passes; a public (or unknown) one is scanned for names from the owner’s acquaint records,
the owner’s own matters (“the operator stated”), private references, session links,
credentials, and, for an unattended writer, @mentions. An unattended writer fails closed.

```pycon
>>> from pubcheck import check
>>> check("Fixed the parser.", repo="octo/app", public=True, log=False).decision
'pass'
```

Three ways in, one check: [`check()`](#pubcheck.check) in Python, `public-text-guard check` on the
command line (exit 0 pass, 1 flag, 2 unavailable), and
`pubcheck.correspond:before_send` as correspond’s `before_send`.

### Functions

| [`check`](#pubcheck.check)(text, \*[, repo, title, more, ...])          | Check `text` (and `title`) for publication to `repo`; never raises.                    |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`check_diff`](#pubcheck.check_diff)([base, repo, repo_dir, body, ...])      | What a change adds, checked for publication to `repo`: the findings (empty: all pass). |
| [`file_hold`](#pubcheck.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.    |
| [`findings`](#pubcheck.findings)(texts, ctx, \*[, detectors])              | `[(category, term)]`, each once, found by `detectors` in any of `texts`.               |

### Classes

| [`Verdict`](#pubcheck.Verdict)(decision[, repo, visibility, ...])   | What the check decided about one text, and why; `to_json()` never holds the text.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|

### *class* pubcheck.Verdict(decision, repo='', visibility='unknown', findings=list(), registry='skipped', unattended=False, destination=None, reason=None, text_hash='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the check decided about one text, and why; [`to_json()`](#pubcheck.Verdict.to_json) never holds the text.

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

### pubcheck.check(text, `*`, repo=None, title=None, more=(), unattended=False, public=None, shared=False, house=False, house_owners=(), audience=None, surface='text', override=None, repo_dir=None, detectors=None, budget=None, writer='pubcheck', log=True, context=None, named_private=None)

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
  [`Verdict`](pubcheck.core.html.md#pubcheck.core.Verdict)

### pubcheck.check_diff(base='origin/main', `*`, repo=None, repo_dir=None, body=None, attended=False, head='HEAD', \*\*check_kwargs)

What a change adds, checked for publication to `repo`: the findings (empty: all pass).

`base` is what the change is compared with (`base...head`, run in `repo_dir`,
default the current directory). `body` is a file holding the PR body, checked as one
more text. With neither `repo` nor a `repo_dir` origin that names one, the target
is presumed public. `attended` and the rest are as in `check_texts()`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiffFinding`](pubcheck.diff.html.md#pubcheck.diff.DiffFinding)]

### pubcheck.file_hold(verdict, `*`, target, text, title=None, more=(), config=None, budget=None, unshared=False)

File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`. Never raises.

`unshared` is for a post whose text must not reach anyone but the owner (a client’s
repository): the text is copied into the hold repo only when it has no outside
collaborators and no teams; otherwise the item names only the target, the reasons and
the key, and the text stays in the local store (`local_only` in the answer).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.findings(texts, ctx, \*, detectors=(<function registry>, <function owner_relation>, <function private_ref>, <function private_doc_ref>, <function person_profile>, <function session_link>, <function credential>, <function scanner_credential>))

`[(category, term)]`, each once, found by `detectors` in any of `texts`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### Modules

| [`base`](pubcheck.base.html.md#module-pubcheck.base)             | What every part of the check shares: the time budget, private files, the settings and the event log.   |
|----------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| [`core`](pubcheck.core.html.md#module-pubcheck.core)             | The check: is this text fit for the repo it is about to be published to?                               |
| [`correspond`](pubcheck.correspond.html.md#module-pubcheck.correspond) | correspond's `before_send` check: the publication check for every write correspond makes.              |
| [`detectors`](pubcheck.detectors.html.md#module-pubcheck.detectors)   | The detectors: what in a text a public reader may not see.                                             |
| [`diff`](pubcheck.diff.html.md#module-pubcheck.diff)             | Check what a change adds: the added lines of each file, plus a PR body, one text at a time.            |
| [`history`](pubcheck.history.html.md#module-pubcheck.history)       | Sweep what a repository already holds: its files, its whole history, its source package.               |
| [`hold`](pubcheck.hold.html.md#module-pubcheck.hold)             | A held post becomes a desk item: an issue in a private repo, labelled for the desk.                    |
| [`named`](pubcheck.named.html.md#module-pubcheck.named)           | Which repositories a text names, the surest to be one first.                                           |
| [`push`](pubcheck.push.html.md#module-pubcheck.push)             | Check what a `git push` publishes, from git's own `pre-push` hook.                                     |
| [`rewrite`](pubcheck.rewrite.html.md#module-pubcheck.rewrite)       | Reword already-published texts a sweep flagged: plan by explicit rules, apply only when told.          |
| [`sdist`](pubcheck.sdist.html.md#module-pubcheck.sdist)           | The newest source package of a project on PyPI, read in memory: each file's path and content.          |
| [`sources`](pubcheck.sources.html.md#module-pubcheck.sources)       | What the check looks up: a repo's visibility, the acquaint registry, private companions.               |
| [`sweep`](pubcheck.sweep.html.md#module-pubcheck.sweep)           | Audit what was already published: gather an account's public texts, scan them with pubcheck.           |
