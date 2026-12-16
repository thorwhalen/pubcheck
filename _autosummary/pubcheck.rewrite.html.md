# pubcheck.rewrite

Reword already-published texts a sweep flagged: plan by explicit rules, apply only when told.

The sweep ([`pubcheck.sweep`](pubcheck.sweep.html.md#module-pubcheck.sweep)) finds texts that would be flagged now. This module is its
second step, built to be hard to misuse:

* **Rules, not judgment.** Only a text whose categories are all covered by a rule is planned.
  The default rules ([`RULES`](#pubcheck.rewrite.RULES)) rewrite another person’s or machine’s home path to a
  neutral form (`$PP/...` for a projects folder, `~` for a home). A credential, an owner
  relation or anything else is reported as `skipped` with the reason: a real credential is
  a rotation, never an edit, and prose needs a human.
* **Dry run first.** [`plan_fixes()`](#pubcheck.rewrite.plan_fixes) only computes `{old, new, diff}`. Nothing is
  written to GitHub unless [`apply_fixes()`](#pubcheck.rewrite.apply_fixes) is called, and the CLI needs `--apply`.
* **Never overwrite what changed.** Before editing, [`apply_fix()`](#pubcheck.rewrite.apply_fix) re-reads the live text
  and refuses unless its hash is the one the sweep scanned; the new text must also be clean
  under the same rules, or the edit is not made.
* **Commit messages cannot be edited**, so they are skipped.

Caveat to state to users: GitHub keeps the edit history of an issue or comment, so a rewrite
hides a path from the page, it does not erase it. Removing it for good means deleting the
text, which this module never does.

### Module Attributes

| [`RULES`](#pubcheck.rewrite.RULES)   | Ordered `(pattern, replacement)` pairs, per category.   |
|----------------------------------------------------------|---------------------------------------------------------|

### Functions

| [`apply_fix`](#pubcheck.rewrite.apply_fix)(fix, \*[, gh, rules])      | Edit one text on GitHub; returns `'edited'` or `'skipped: <why>'`.                             |
|---------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`apply_fixes`](#pubcheck.rewrite.apply_fixes)(fixes, \*[, gh])         | Apply each plan; yields `(fix, outcome)`.                                                      |
| [`plan_fixes`](#pubcheck.rewrite.plan_fixes)(units, hits, \*[, rules]) | One plan per hit: `status` is `fix` (with `new_text` and `diff`) or `skipped` (with `reason`). |
| [`rewrite_text`](#pubcheck.rewrite.rewrite_text)(text[, rules])          | Apply every rule, in order.                                                                    |

### pubcheck.rewrite.RULES *: [Mapping](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [Sequence](https://docs.python.org/3/library/collections.abc.html#collections.abc.Sequence)[[tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [str](https://docs.python.org/3/builtins/stdtypes.html#str)]]]* *= {'abs-path': (('(?<![\\\\w.$])/Users/[A-Za-z][\\\\w.-]\*/Dropbox/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/root/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/(?:Users|home)/[A-Za-z][\\\\w.-]\*', '~'), ('(?<![\\\\w.$])/root(?=/)', '~'))}*

Ordered `(pattern, replacement)` pairs, per category. Specific before general.

### pubcheck.rewrite.apply_fix(fix, \*, gh=<function gh_json>, rules={'abs-path': (('(?<![\\\\w.$])/Users/[A-Za-z][\\\\w.-]\*/Dropbox/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/root/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/(?: Users|home)/[A-Za-z][\\\\w.-]\*', '~'), ('(?<![\\\\w.$])/root(?=/)', '~'))})

Edit one text on GitHub; returns `'edited'` or `'skipped: <why>'`. Writes only if safe.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.rewrite.apply_fixes(fixes, \*, gh=<function gh_json>, \*\*kw)

Apply each plan; yields `(fix, outcome)`.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`Mapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Mapping), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.rewrite.plan_fixes(units, hits, `*`, rules={'abs-path': (('(?<![\\\\w.$])/Users/[A-Za-z][\\\\w.-]\*/Dropbox/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/root/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/(?:Users|home)/[A-Za-z][\\\\w.-]\*', '~'), ('(?<![\\\\w.$])/root(?=/)', '~'))})

One plan per hit: `status` is `fix` (with `new_text` and `diff`) or `skipped` (with `reason`).

A hit is fixable only if every category is covered by `rules`, the text still hashes to
what the scan saw, and the rewrite changes it. Plans carry text: keep them local.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

### pubcheck.rewrite.rewrite_text(text, rules={'abs-path': (('(?<![\\\\w.$])/Users/[A-Za-z][\\\\w.-]\*/Dropbox/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/root/py/proj(?=/|\\\\b)', '$PP'), ('(?<![\\\\w.$])/(?:Users|home)/[A-Za-z][\\\\w.-]\*', '~'), ('(?<![\\\\w.$])/root(?=/)', '~'))})

Apply every rule, in order.

```pycon
>>> rewrite_text("see /Users/zed/Dropbox/py/proj/t/pkg/a.py and /home/ann/x")
'see $PP/t/pkg/a.py and ~/x'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)
