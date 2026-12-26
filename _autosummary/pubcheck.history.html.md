# pubcheck.history

Sweep what a repository already holds: its files, its whole history, its source package.

[`pubcheck.check()`](pubcheck.html.md#pubcheck.check) judges a text before it goes out and [`pubcheck.push`](pubcheck.push.html.md#module-pubcheck.push) what a push
adds. This looks at what is public already: for each repository every commit message, tag
message and added line that GitHub serves (all branches, tags and notes with their
names, the commits of all pull requests), the current files, and with `package` the newest source package on PyPI.

[`sweep_history()`](#pubcheck.history.sweep_history) gives one JSON-ready line per repository, and never the text it found:

```default
{"repo": "octo/app", "status": "whole", "names": "checked", "unread": [],
 "counts": {"credential": 1},
 "found": {"credential": {"config.py": {"github_token":
     {"commits": 2, "first": "1a2b3c4d", "current": false}}}}}
```

A finding is a category, a path and what was found there: a credential’s pattern, `person:`
or `org:` and an id for a name of the registry, `text:` and an id for a phrase or a path. An
id is made with a key kept on this machine: it is the same from one run to the next, so that
two reports can be compared, and tells nobody else what it stands for. A path that holds what
was found, or a part of a name found in its file, is replaced by an id too.

`commits` is how many commits (or tags) publish the finding, `first` the oldest of them;
0 and `null` for what shows only in a file as a whole, whose lines came one by one.
`current` says whether the default branch’s file, read whole as it is now, shows it (`null`:
not known, or a message). `counts` is the number of findings of each category.

`status` is `whole`; `partial` (out of time or an error: `unread` says so, or the
package’s own `unread`); `failed`
(nothing could be read); `private` or `fork` (left out). `names` says whether the
registry’s names were looked for: `checked`, `partly` or `not checked`. `refs` and
`rules` are digests of what was there to read and of what it was read with, and `swept_at`
the time (Unix).

**What a miss and a false alarm cost.** A miss stays public, a false alarm costs a look. So
every detector runs, nothing is masked, and the reader sorts by category and path. One thing is
not seen: a text whose lines came in separate commits and which is no longer in the current
files, since each commit is read by the lines it adds.

Each repository is cloned to a temporary folder, one at a time; a checkout named instead of
`OWNER/REPO` only lends objects to that clone, so that what it holds and never pushed is not
taken for published. Lines are kept in a private file, and a run that is started again gives a
kept line for a repository read whole that has not changed since.

### Module Attributes

| [`SWEEP_SECONDS`](#pubcheck.history.SWEEP_SECONDS)     | Seconds one repository may take, its clone and its package included.               |
|--------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`ASK_SECONDS`](#pubcheck.history.ASK_SECONDS)       | Seconds to ask GitHub about one repository, and to ask the registry for its names. |
| [`FRESH_SECONDS`](#pubcheck.history.FRESH_SECONDS)     | the registry grows.                                                                |
| [`OWNER_CAP`](#pubcheck.history.OWNER_CAP)         | The most repositories `gh` lists of one owner.                                     |
| [`NOT_LOCATED`](#pubcheck.history.NOT_LOCATED)       | Where something is when time ran out before the place was known.                   |
| [`TRIAL_MERGES`](#pubcheck.history.TRIAL_MERGES)      | served, but nobody's text.                                                         |
| [`MESSAGES`](#pubcheck.history.MESSAGES)          | messages, and the names of the refs themselves.                                    |
| [`LONG_NAME`](#pubcheck.history.LONG_NAME)         | A name of so many letters is looked for inside the words of a path too.            |
| [`PLAIN`](#pubcheck.history.PLAIN)             | Letters that do not come apart into a plain one and its accent.                    |
| [`OPAQUE`](#pubcheck.history.OPAQUE)            | more likely a key, whatever its form, than a name.                                 |
| [`PIECES`](#pubcheck.history.PIECES)            | Pieces between underscores that are looked at together.                            |
| [`PATH_DETECTORS`](#pubcheck.history.PATH_DETECTORS)    | the others look for sentences.                                                     |
| [`Found`](#pubcheck.history.Found)             | `term` is the text found, and never leaves here.                                   |
| [`HISTORY_DETECTORS`](#pubcheck.history.HISTORY_DETECTORS) | all that an attended check does, and any machine's paths.                          |

### Functions

| [`default_out`](#pubcheck.history.default_out)()                                     | Where the lines are kept: beside the check's own log, never in a checkout.                                                                               |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`exit_code`](#pubcheck.history.exit_code)(lines)                                  | 0 nothing found, 1 something found, 2 a repository was not read whole.                                                                                   |
| [`extra_patterns`](#pubcheck.history.extra_patterns)(text, ctx)                         | The patterns of [`pubcheck.sweep.EXTRA_PATTERNS`](pubcheck.sweep.html.md#pubcheck.sweep.EXTRA_PATTERNS): any machine's home folder. |
| [`github_url`](#pubcheck.history.github_url)(repo)                                  | Where `repo` is cloned from.                                                                                                                             |
| [`machine_key`](#pubcheck.history.machine_key)()                                     | The key of this machine's ids, made at the first use.                                                                                                    |
| [`owned_repositories`](#pubcheck.history.owned_repositories)(owner, \*[, gh])               | The public repositories of `owner`, each with whether it is a fork.                                                                                      |
| [`sweep_history`](#pubcheck.history.sweep_history)([repos, owners, out, package, ...]) | The line of each of `repos` and of the public repositories of `owners`, as soon as it is known.                                                          |
| [`sweep_repository`](#pubcheck.history.sweep_repository)(repo, \*[, reference, ...])      | The line of one repository (see the module), whatever its visibility; never raises for what goes wrong on the way.                                       |
| [`target`](#pubcheck.history.target)(named)                                     | `(OWNER/REPO, its checkout or None)` of what a caller names: a repository, or the path of a checkout, written with a leading `.`, `/` or `~`.            |

### pubcheck.history.ASK_SECONDS *= 20.0*

Seconds to ask GitHub about one repository, and to ask the registry for its names.

### pubcheck.history.FRESH_SECONDS *= 86400.0*

the registry grows.

* **Type:**
  A kept line of an unchanged repository is given again for this long

### pubcheck.history.Found

`term` is the text found, and never leaves here.

* **Type:**
  Findings as `(category, what, term)`

alias of [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.history.HISTORY_DETECTORS *= (<function registry>, <function owner_relation>, <function private_ref>, <function private_doc_ref>, <function person_profile>, <function session_link>, <function credential>, <function scanner_credential>, <function extra_patterns>)*

all that an attended check does, and any machine’s paths.

* **Type:**
  What a sweep looks for

### pubcheck.history.LONG_NAME *= 8*

A name of so many letters is looked for inside the words of a path too.

### pubcheck.history.MESSAGES *= ('(commit message)', '(tag message)')*

messages, and the names of the refs themselves.

* **Type:**
  Places that are in no file

### pubcheck.history.NOT_LOCATED *= '(not located)'*

Where something is when time ran out before the place was known.

### pubcheck.history.OPAQUE *= re.compile('(?=[A-Za-z]\*[0-9])(?=[0-9]\*[A-Za-z])[A-Za-z0-9]{16,}')*

more likely a key, whatever its form, than a name.

* **Type:**
  A long run of letters and digits

### pubcheck.history.OWNER_CAP *= 4000*

The most repositories `gh` lists of one owner.

### pubcheck.history.PATH_DETECTORS *= (<function registry>, <function private_ref>, <function credential>)*

the others look for sentences.

* **Type:**
  What the words of a path are searched for

### pubcheck.history.PIECES *= 12*

Pieces between underscores that are looked at together.

### pubcheck.history.PLAIN *= {198: 'Ae', 208: 'D', 216: 'Oe', 222: 'Th', 230: 'ae', 240: 'd', 248: 'oe', 254: 'th', 272: 'D', 273: 'd', 305: 'i', 321: 'L', 322: 'l', 338: 'Oe', 339: 'oe'}*

Letters that do not come apart into a plain one and its accent.

### pubcheck.history.SWEEP_SECONDS *= 600.0*

Seconds one repository may take, its clone and its package included.

### pubcheck.history.TRIAL_MERGES *= re.compile('\\\\srefs/pull/\\\\d+/merge$')*

served, but nobody’s text.

* **Type:**
  GitHub’s own trial merges of open pull requests

### pubcheck.history.default_out()

Where the lines are kept: beside the check’s own log, never in a checkout.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### pubcheck.history.exit_code(lines)

0 nothing found, 1 something found, 2 a repository was not read whole.

```pycon
>>> exit_code([]), exit_code([{"status": "whole", "counts": {"credential": 1}}])
(0, 1)
>>> exit_code([{"status": "partial", "counts": {}}, {"status": "private"}])
2
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### pubcheck.history.extra_patterns(text, ctx)

The patterns of [`pubcheck.sweep.EXTRA_PATTERNS`](pubcheck.sweep.html.md#pubcheck.sweep.EXTRA_PATTERNS): any machine’s home folder.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.history.github_url(repo)

Where `repo` is cloned from.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.history.machine_key()

The key of this machine’s ids, made at the first use.

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)

### pubcheck.history.owned_repositories(owner, \*, gh=<function gh_json>)

The public repositories of `owner`, each with whether it is a fork.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bool`](https://docs.python.org/3/builtins/functions.html#bool)]

### pubcheck.history.sweep_history(repos=(), \*, owners=(), out=None, package=False, fresh_seconds=86400.0, gh=<function gh_json>, \*\*options)

The line of each of `repos` and of the public repositories of `owners`, as soon as
it is known.

`out` is the file the lines are kept in ([`default_out()`](#pubcheck.history.default_out)), made readable by its
owner only; a repository read whole less than `fresh_seconds` ago and unchanged since is
not read again. A private repository, and an owner’s fork (the history of another
project), is left out with a line that says so; a fork named in `repos` is read.
`options` go to [`sweep_repository()`](#pubcheck.history.sweep_repository).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### pubcheck.history.sweep_repository(repo, \*, reference=None, seconds=600.0, package=False, vocab=(), detectors=(<function registry>, <function owner_relation>, <function private_ref>, <function private_doc_ref>, <function person_profile>, <function session_link>, <function credential>, <function scanner_credential>, <function extra_patterns>), url_of=<function github_url>, fetch=<function fetch>, kept=<function <lambda>>)

The line of one repository (see the module), whatever its visibility; never raises for
what goes wrong on the way.

`reference` is a checkout to take objects from, `vocab` the registry’s rows, and
`kept` gives the line kept for a repository whose refs have a digest, if any.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.history.target(named)

`(OWNER/REPO, its checkout or None)` of what a caller names: a repository, or the
path of a checkout, written with a leading `.`, `/` or `~`.

```pycon
>>> target("octo/app")
('octo/app', None)
>>> target("octo")
Traceback (most recent call last):
    ...
ValueError: not OWNER/REPO, nor the path of a checkout of a GitHub repository: octo
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path) | [`None`](https://docs.python.org/3/builtins/constants.html#None)]
