# pubcheck.push

Check what a `git push` publishes, from git’s own `pre-push` hook.

The other surfaces check what an agent or a connector posts. This one also covers commits
made by hand, in an editor or a terminal, because git itself runs it. Install it by calling
the command from a `pre-push` hook (one repository’s, or a global `core.hooksPath`):

```default
public-text-guard pre-push "$1" "$2"    # git gives the refs on stdin
[ $? -eq 10 ] && exit 1                 # only a finding stops the push
```

For a GitHub target not known to be private it reads what the target does not have yet: each
commit’s message, the names of the files it adds or changes, the lines it adds to them (a line
added and removed again is still published history; in a merge, the lines no parent has), and
the messages of annotated tags. Files are read by their content, not from git’s diff text, so
no attribute, quoting or encoding hides a line. It looks for [`PUSH_DETECTORS`](#pubcheck.push.PUSH_DETECTORS): names from
the registry, a description of a person, a credential.

The exit code is [`FOUND`](#pubcheck.push.FOUND) on a finding and only then, so that a hook can tell it from a
command that is missing, old or broken. Whatever could not be checked is said and does not
stop the push: a hook that runs on every push must never be the reason an ordinary one fails.
A finding made before something went wrong still counts.

```pycon
>>> pieces("abcdefgh", size=5, overlap=2)
['abcde', 'defgh']
```

### Module Attributes

| [`PUSH_DETECTORS`](#pubcheck.push.PUSH_DETECTORS)   | What stops a push.                                                       |
|-------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`FOUND`](#pubcheck.push.FOUND)            | no shell, shim or Python error uses it.                                  |
| [`OVERRIDE_ENV`](#pubcheck.push.OVERRIDE_ENV)     | Set to any value for one push, to publish despite the findings.          |
| [`PUSH_SECONDS`](#pubcheck.push.PUSH_SECONDS)     | Seconds the whole check may take, and of those, each question to GitHub. |
| [`PUSH_CHARS`](#pubcheck.push.PUSH_CHARS)       | The most characters read of a whole push.                                |
| [`BATCH_CHARS`](#pubcheck.push.BATCH_CHARS)      | a check per text would make a large push slow.                           |

### Functions

| [`check_push`](#pubcheck.push.check_push)(refs, \*, remote, url[, repo_dir, ...])   | Check what a push of `refs` to `url` publishes.                                                                                                           |
|-------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`github_repo`](#pubcheck.push.github_repo)(url, \*[, ssh_hostname, note])           | `owner/repo` when `url` pushes to GitHub, by any of its addresses or an ssh alias; `gist.github.com/ID` for a gist.                                       |
| [`main`](#pubcheck.push.main)(remote, url, \*[, refs, out])                   | The hook: [`FOUND`](#pubcheck.push.FOUND) on a finding, else 0.                                                                    |
| [`own_names`](#pubcheck.push.own_names)(repo, \*, git)                             | The writer's own names, no news to anybody: the repository's owner, git's `user.name`.                                                                    |
| [`pieces`](#pubcheck.push.pieces)(text, \*[, size, overlap])                    | `text` in pieces of `size` characters that overlap, so nothing is cut in two unseen.                                                                      |
| [`published_texts`](#pubcheck.push.published_texts)(tips, known, \*, git[, note])        | `(place, text)` for all that `tips` add to the `known` commits: messages, and for each file a commit touches, its name and the lines it had in no parent. |
| [`pushed_tips`](#pubcheck.push.pushed_tips)(refs)                                    | `(pushed, already there)` object names of git's `pre-push` lines.                                                                                         |

### Classes

| [`PushReport`](#pubcheck.push.PushReport)([findings, unread, confirmed_public])   | What a push check found: `findings` as `(place, categories)`, and what it did not read.   |
|-----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|

### pubcheck.push.BATCH_CHARS *= 400000*

a check per text would make a large push slow.

* **Type:**
  Characters given to one check

### pubcheck.push.FOUND *= 10*

no shell, shim or Python error uses it.

* **Type:**
  The exit code of a finding

### pubcheck.push.OVERRIDE_ENV *= 'PUBCHECK_PUSH_OK'*

Set to any value for one push, to publish despite the findings.

### pubcheck.push.PUSH_CHARS *= 40000000*

The most characters read of a whole push.

### pubcheck.push.PUSH_DETECTORS *= (<function registry>, <function person_profile>, <function credential>)*

What stops a push. Code says more than prose does, so the prose rules do not run here.

### pubcheck.push.PUSH_SECONDS *= 30.0*

Seconds the whole check may take, and of those, each question to GitHub.

### *class* pubcheck.push.PushReport(findings=list(), unread=list(), confirmed_public=True)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What a push check found: `findings` as `(place, categories)`, and what it did not read.

#### note(text)

Say once that something was not checked.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.push.check_push(refs, \*, remote, url, repo_dir=None, seconds=30.0, max_chars=40000000, detectors=(<function registry>, <function person_profile>, <function credential>), check=None, visibility=None)

Check what a push of `refs` to `url` publishes. `visibility`: known answers.

Never raises for what goes wrong on the way: it is noted, beside the findings so far.

* **Return type:**
  [`PushReport`](#pubcheck.push.PushReport)

### pubcheck.push.github_repo(url, \*, ssh_hostname=<function \_ssh_hostname>, note=None)

`owner/repo` when `url` pushes to GitHub, by any of its addresses or an ssh alias;
`gist.github.com/ID` for a gist. `note` is told of an ssh host that nothing resolves.

```pycon
>>> alias = {"gh-work": "github.com"}.get
>>> [github_repo(u, ssh_hostname=alias) for u in ("git@github.com:octo/app.git",
...     "https://www.github.com/octo/app", "ssh://git@ssh.github.com:443/octo/app.git",
...     "gh-work:octo/app", "git@github.com:/octo/app.git")] == ["octo/app"] * 5
True
>>> [github_repo(u, ssh_hostname=alias) for u in ("git@gist.github.com:0a1b.git",
...     "git@example.org:octo/app", "../app.git", "/srv/app.git", "C:/app")]
['gist.github.com/0a1b', None, None, None, None]
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.push.main(remote, url, `*`, refs=None, out=None, \*\*kwargs)

The hook: [`FOUND`](#pubcheck.push.FOUND) on a finding, else 0. Says why on `out` (stderr).

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### pubcheck.push.own_names(repo, `*`, git)

The writer’s own names, no news to anybody: the repository’s owner, git’s `user.name`.

* **Return type:**
  [`frozenset`](https://docs.python.org/3/builtins/stdtypes.html#frozenset)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### pubcheck.push.pieces(text, `*`, size=50000, overlap=1500)

`text` in pieces of `size` characters that overlap, so nothing is cut in two unseen.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### pubcheck.push.published_texts(tips, known, \*, git, note=<function <lambda>>)

`(place, text)` for all that `tips` add to the `known` commits: messages, and for
each file a commit touches, its name and the lines it had in no parent.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.push.pushed_tips(refs)

`(pushed, already there)` object names of git’s `pre-push` lines.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]
