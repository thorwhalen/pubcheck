# pubcheck.diff

Check what a change adds: the added lines of each file, plus a PR body, one text at a time.

A pull request to a public repository is a set of files, and what it adds is what needs
checking. [`added_lines()`](#pubcheck.diff.added_lines) reads the lines a diff adds, by file; [`check_diff()`](#pubcheck.diff.check_diff)
passes each file’s added lines (cut into chunks the check accepts) and the body through
[`pubcheck.check()`](pubcheck.html.md#pubcheck.check), and returns one [`DiffFinding`](#pubcheck.diff.DiffFinding) per text that does not pass,
naming where and which categories, never the text itself.

```pycon
>>> from pubcheck.diff import format_finding, DiffFinding
>>> format_finding(DiffFinding("a.py", "flag", ["credential"]))
'a.py: flag credential'
```

### Module Attributes

| [`BODY`](#pubcheck.diff.BODY)                    | The place name of the PR body among the checked texts.                                         |
|--------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`CHUNK`](#pubcheck.diff.CHUNK)                   | Characters per check; below `MAX_TEXT` (longer texts are held unchecked) with room for `more`. |
| [`NAMED_LOOKUPS_IN_CHANGE`](#pubcheck.diff.NAMED_LOOKUPS_IN_CHANGE) | The most repositories one unattended change is looked up for, and the seconds it takes.        |

### Functions

| [`added_lines`](#pubcheck.diff.added_lines)([base, repo_dir, head])               | The lines a diff from `base` adds, by file (everything but deletions; renames count as adds).   |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| [`check_diff`](#pubcheck.diff.check_diff)([base, repo, repo_dir, body, ...])     | What a change adds, checked for publication to `repo`: the findings (empty: all pass).          |
| [`check_texts`](#pubcheck.diff.check_texts)(texts, \*[, repo, repo_dir, ...])     | Check each text of `texts` (lines by place) and return the findings, in place order.            |
| [`chunks`](#pubcheck.diff.chunks)(lines, \*[, size])                         | `lines` joined into texts of at most about `size` characters, never splitting a line.           |
| [`exit_code`](#pubcheck.diff.exit_code)(findings)                               | The exit code of a set of findings: 0 none, 1 a flag, 2 something could not be checked.         |
| [`format_finding`](#pubcheck.diff.format_finding)(finding)                           | `path: decision categories`: the line a caller prints for one finding.                          |
| [`resolve_target`](#pubcheck.diff.resolve_target)(repo, repo_dir, \*, attended, ...) | `(repo, repo_dir, public)` for the checks of one change: the target is asked once.              |

### Classes

| [`DiffFinding`](#pubcheck.diff.DiffFinding)(where, decision[, categories, ...])   | One text of a change that did not pass: where, the decision and the categories.   |
|----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### pubcheck.diff.BODY *= '(PR body)'*

The place name of the PR body among the checked texts.

### pubcheck.diff.CHUNK *= 60000*

Characters per check; below `MAX_TEXT` (longer texts are held unchecked) with room for `more`.

### *class* pubcheck.diff.DiffFinding(where, decision, categories=list(), reason=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One text of a change that did not pass: where, the decision and the categories.

#### *property* exit_code *: [int](https://docs.python.org/3/builtins/functions.html#int)*

1 for a flag, 2 for anything that could not be checked.

### pubcheck.diff.NAMED_LOOKUPS_IN_CHANGE *= 20*

The most repositories one unattended change is looked up for, and the seconds it takes.

### pubcheck.diff.added_lines(base='origin/main', `*`, repo_dir=None, head='HEAD')

The lines a diff from `base` adds, by file (everything but deletions; renames count as adds).

Each file is diffed on its own, by its literal name, and only lines inside hunks are
taken, so no added line can pass for a file header. A binary file maps to `[BINARY]`;
a file that adds no lines (empty, mode-only) maps to `[]`: its name is still checked.
`repo_dir` may be any folder of the checkout. Raises `RuntimeError` when git counts
lines in a file and shows none.

```pycon
>>> added_lines.__name__
'added_lines'
```

### pubcheck.diff.check_diff(base='origin/main', `*`, repo=None, repo_dir=None, body=None, attended=False, head='HEAD', \*\*check_kwargs)

What a change adds, checked for publication to `repo`: the findings (empty: all pass).

`base` is what the change is compared with (`base...head`, run in `repo_dir`,
default the current directory). `body` is a file holding the PR body, checked as one
more text. With neither `repo` nor a `repo_dir` origin that names one, the target
is presumed public. `attended` and the rest are as in [`check_texts()`](#pubcheck.diff.check_texts).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiffFinding`](#pubcheck.diff.DiffFinding)]

### pubcheck.diff.check_texts(texts, `*`, repo=None, repo_dir=None, attended=False, check=None, chunk_size=60000, \*\*check_kwargs)

Check each text of `texts` (lines by place) and return the findings, in place order.

`attended` says somebody reads the result (a hosted runner has no name registry, so
the generic detectors run and a missing registry does not hold): otherwise the check
runs unattended and fails closed. `check` is the check function (default
[`pubcheck.check()`](pubcheck.html.md#pubcheck.check)); `check_kwargs` go to it (`surface=`, `budget=`…).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiffFinding`](#pubcheck.diff.DiffFinding)]

### pubcheck.diff.chunks(lines, `*`, size=60000)

`lines` joined into texts of at most about `size` characters, never splitting a line.

```pycon
>>> list(chunks(["ab", "cd", "ef"], size=5))
['ab\ncd', 'ef']
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### pubcheck.diff.exit_code(findings)

The exit code of a set of findings: 0 none, 1 a flag, 2 something could not be checked.

```pycon
>>> exit_code([]), exit_code([DiffFinding("a", "flag")])
(0, 1)
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### pubcheck.diff.format_finding(finding)

`path: decision categories`: the line a caller prints for one finding.

```pycon
>>> format_finding(DiffFinding("(PR body)", "unavailable"))
'(PR body): unavailable'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.diff.resolve_target(repo, repo_dir, `*`, attended, check_kwargs)

`(repo, repo_dir, public)` for the checks of one change: the target is asked once.

Mirrors what [`pubcheck.check()`](pubcheck.html.md#pubcheck.check) does per call (origin of `repo_dir` when no
`repo`; a fresh GitHub lookup when unattended, the shared cache when attended), so
that N chunks make one lookup, not N. A target that cannot be named stays as given
(`public` None); an unknown visibility is public, as in [`pubcheck.check()`](pubcheck.html.md#pubcheck.check).
