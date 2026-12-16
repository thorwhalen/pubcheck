# pubcheck.sweep

Audit what was already published: gather an account’s public texts, scan them with pubcheck.

`pubcheck.check` judges one text before it is posted. A sweep answers the other question:
*which of the texts already posted would be flagged now?* Two steps, each resumable:

1. [`gather()`](#pubcheck.sweep.gather) finds every issue and PR the account created or updated in a window
   (`gh search`, split by day because search caps at 1000 results, throttled), fetches
   each one’s title, body, comments, reviews, review comments and PR commit messages in one
   GraphQL query, and keeps the author’s own texts created inside the window in repos that
   are public. Every response is cached, so a run stopped by a rate limit resumes.
2. [`scan()`](#pubcheck.sweep.scan) runs each unit through [`pubcheck.check()`](pubcheck.html.md#pubcheck.check) and records, per flagged unit,
   only categories, the rule names behind them, the URL and a hash of the text, never the
   text or a matched term.

A unit is `{repo, kind, number, url, ref, created, text}`; `ref` is what a later edit
needs (the issue or PR number for a body, the node id for a comment, the sha for a commit).
Rewriting texts in place is deliberately not part of this module: it needs explicit rules
and a diff review, and a real credential is a rotation, never an edit.

The two gaps a sweep exposes in the single-text check are handled here, by seam: \*other
machines’ paths\* ([`EXTRA_PATTERNS`](#pubcheck.sweep.EXTRA_PATTERNS), passed as `extra_patterns`) and \*credential
false positives\* on commit SHAs and prose such as `pass: tests` ([`mask_noise()`](#pubcheck.sweep.mask_noise)).

### Module Attributes

| [`GhRunner`](#pubcheck.sweep.GhRunner)       | a callable `(args) -> parsed JSON or None`.                                    |
|-----------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`EXTRA_PATTERNS`](#pubcheck.sweep.EXTRA_PATTERNS) | Patterns a text can carry from another machine of the same fleet, by category. |

### Functions

| [`fetch_item`](#pubcheck.sweep.fetch_item)(repo, number, \*, cache[, gh])       | One issue or PR with its comments, reviews and commits, from the cache or GraphQL.                |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------|
| [`find_targets`](#pubcheck.sweep.find_targets)(owners, since, until, \*, cache)   | `{(repo, number): 'prs'|'issues'}` created or updated in `[since, until)`, day by day.            |
| [`gather`](#pubcheck.sweep.gather)(owners, since, until, \*, cache[, ...])  | Yield the units of every public item the owners' accounts touched in `[since, until)`.            |
| [`gh_json`](#pubcheck.sweep.gh_json)(args)                                   | Run `gh` and parse its JSON output; `None` on any failure (the caller retries).                   |
| [`mask_noise`](#pubcheck.sweep.mask_noise)(text, \*[, is_word])                 | Hide what the generic credential shape mistakes for a secret, for the scan only.                  |
| [`public_repos`](#pubcheck.sweep.public_repos)(repos, \*, cache[, gh])            | The repos GitHub says are public; the answers are cached, an unknown one is left out.             |
| [`scan`](#pubcheck.sweep.scan)(units, \*[, check, extra_patterns, ...])   | Yield one hit per flagged unit: categories, rule names, URL and a hash, never the text.           |
| [`sweep`](#pubcheck.sweep.sweep)(owners, since, until, out_dir, \*[, ...]) | Gather then scan; writes `units.jsonl` and `hits.jsonl` in `out_dir`; returns counts by category. |
| [`units_of`](#pubcheck.sweep.units_of)(repo, number, node, \*, since, ...)    | The author's texts of one item created in `[since, until)` (commit messages: any author).         |

### pubcheck.sweep.EXTRA_PATTERNS *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]* *= {'abs-path': '(?<![\\\\w.$])/(?:Users|home)/[A-Za-z][\\\\w.-]\*|(?<![\\\\w.$])/root/[\\\\w.-]+'}*

Patterns a text can carry from another machine of the same fleet, by category. The
single-text check knows only the local home folder; a sweep reads text written anywhere.

### pubcheck.sweep.GhRunner

a callable `(args) -> parsed JSON or None`.

* **Type:**
  `gh` is the one external dependency

alias of [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), …]], [`object`](https://docs.python.org/3/builtins/functions.html#object)]

### pubcheck.sweep.fetch_item(repo, number, \*, cache, gh=<function gh_json>)

One issue or PR with its comments, reviews and commits, from the cache or GraphQL.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.sweep.find_targets(owners, since, until, \*, cache, gh=<function gh_json>, pause=3.0)

`{(repo, number): 'prs'|'issues'}` created or updated in `[since, until)`, day by day.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`int`](https://docs.python.org/3/builtins/functions.html#int)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### pubcheck.sweep.gather(owners, since, until, \*, cache, author=None, gh=<function gh_json>, workers=6, pause=3.0)

Yield the units of every public item the owners’ accounts touched in `[since, until)`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### pubcheck.sweep.gh_json(args)

Run `gh` and parse its JSON output; `None` on any failure (the caller retries).

* **Return type:**
  [`object`](https://docs.python.org/3/builtins/functions.html#object)

### pubcheck.sweep.mask_noise(text, `*`, is_word=None)

Hide what the generic credential shape mistakes for a secret, for the scan only.

A 40- or 64-hex commit SHA, and a `pass:` / `password=` whose value is a plain word
(`pass: tests`) are replaced by a placeholder. `is_word` decides what a plain word is
(default: pubcheck’s stop-word and system-dictionary test); with none, only SHAs go.

```pycon
>>> mask_noise("merged 0123456789abcdef0123456789abcdef01234567 (pass: tests)", is_word=lambda w: True)
'merged <sha> (pass: <word>)'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.sweep.public_repos(repos, \*, cache, gh=<function gh_json>)

The repos GitHub says are public; the answers are cached, an unknown one is left out.

* **Return type:**
  [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### pubcheck.sweep.scan(units, \*, check=None, extra_patterns=None, budget=20.0, mask=<function mask_noise>)

Yield one hit per flagged unit: categories, rule names, URL and a hash, never the text.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### pubcheck.sweep.sweep(owners, since, until, out_dir, \*, author=None, gh=<function gh_json>, check=None, pause=3.0)

Gather then scan; writes `units.jsonl` and `hits.jsonl` in `out_dir`; returns counts by category.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`int`](https://docs.python.org/3/builtins/functions.html#int)]

### pubcheck.sweep.units_of(repo, number, node, `*`, since, until, author)

The author’s texts of one item created in `[since, until)` (commit messages: any author).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]
