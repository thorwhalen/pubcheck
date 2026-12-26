> built 2026-12-26 11:16 UTC from 748fd6c (main) · pubcheck 0.0.29. Details: build_info.json

# index.html.md

# pubcheck

One publication check for every writer: is this text fit for the repository it is about to be published to?

```bash
pip install pubcheck
printf '%s' "$BODY" | public-text-guard check --repo octo/app --unattended
# exit 0 pass, 1 flag, 2 unavailable; one JSON line naming the categories, never the text
```

```python
from pubcheck import check

v = check("As the owner asked, we fixed it.", repo="octo/app")
v.decision, v.categories  # ('flag', ['owner-relation'])
```

A private target passes untouched. A public one, or one whose visibility is unknown, is scanned for:

- `registry`: names from the owner’s acquaint records that its readers may not see (`acquaint disclosure --audience '{"scope": "public"}'`, or the shared conversation’s own audience);
- `owner-relation`: the owner’s own preferences, corrections or relations (“the operator stated”, “my agents”);
- `private-ref`: repos known to be private, private companions, this machine’s home folder, and your own `private_patterns`. An **unattended** check also asks GitHub about up to five repositories the text names that this machine never looked up, within four seconds (`pubcheck.diff`: up to twenty for a whole change, within eight); those that prove public do not count, up to four times as many in all. One it could not ask about (no time left, `gh` signed out or refused) does not hold the post, and the event log, where the check writes one, counts it (`named_lookup_gap`);
- `person-profile`: a passage that describes a person, whoever they are: at least four kinds of personal detail (a relative, an age, a place, friends or school, tastes, a name) within 1,500 characters. It needs no registry, and one detail alone never counts;
- `session-link`: Claude session links;
- `credential`: credential-shaped strings (the patterns of `openloops.egress`), plus what an external secret scanner finds when you set `credential_scanner`;
- `mention`: `@login` and `@org/team` outside code, for an **unattended** writer only, since a mention notifies a person.

## Attended and unattended writers

An attended writer (an agent session someone is driving) proceeds without the registry when acquaint cannot be asked, and the gap is logged. An unattended writer (a connector, a scheduled job, anything that posts with nobody reading first) fails closed: a missing registry, a lookup out of time or any error is `unavailable` (exit 2), and the text must be held, never posted.

## Three ways in, one check

- **Python**: `pubcheck.check(text, repo=..., title=..., unattended=...)` returns a `Verdict`.
- **CLI**: `public-text-guard check --repo OWNER/REPO [--unattended] [--title T] [--hold TARGET] [--terms]`, the text on stdin. `--terms` adds the matched terms, for a local author who has to reword; `--hold` files a held post as a desk item. `--deadline UNIX_TIME` is when the caller gives up (a hook that kills the command at a timeout passes it): the check counts its budget from its own start and answers a second before the earlier of the two, so a loaded machine gets a verdict instead of a killed process. A check that ran out of time, or took over 3 s, logs what each lookup cost (`slow_check`, program names and seconds only).
- **correspond**: at the top of `~/.config/correspond/config.toml`, `before_send = "pubcheck.correspond:before_send"`. Every write to a public audience is checked unattended; a held one raises correspond’s `NeedsApproval` with the categories, and on a real send (not a dry run) becomes a desk item.

## Shared targets: names their readers may not see

A private repository with outside collaborators, an organisation’s repository, a group chat or an email is read by some people, not by everyone you work with. correspond’s check scans such a write (`check(text, repo=..., shared=True, audience=...)`) for credentials, session links, your other private work, @mentions, and the names one of its readers may not see: a post to client A’s repository that names client B is held.

- `audience` is what `pubcheck.correspond.disclosure_audience` makes of correspond’s `Audience`. acquaint judges each listed reader by the tier and links you recorded for them, and the members nobody can list at the clearance recorded for their organisation or group, or as strangers when there is none.
- The readers’ own names pass (unless the record is sealed from somebody: a person acquaint can name, or a name it does not know), and so do those of the organisation that owns the target. A Bcc address or an invitation not accepted yet is hidden from the others, so in such a conversation the readers’ names are held too.
- With no `audience`, or when correspond could not list the readers (unlisted collaborators, an internal repository, an address that may be a mailing list, an address copied after the readers were worked out), everyone is a stranger: every name a public reader may not see is held, the listed readers’ names included.
- The answer about an audience is asked fresh for each write. When acquaint cannot give it, or says that it could not read one of its records (it says so of a person’s main file, not yet of the others), an unattended check is `unavailable` and the write is held. A public target is treated the same, except that a copy of the answer up to seven days old serves first.
- You are never a reader to hide a name from. correspond marks you on some channels; list your own addresses under `own_identities` for the others (your address in Cc, or your login when `private_owner` is an organisation). An email to your own addresses only is not checked, not even for credentials, like any other conversation with yourself. An address that may be a mailing list (`team`, `info` or `list` in its name, say) is always checked, yours or not.
- An organisation of your own can be named in a shared post once you list its GitHub login under `own_organisations` and record that login in its acquaint record. All the names in that record then pass, aliases and code names included, but not its email addresses and numbers. They pass only when acquaint knows everybody who reads the post: an email or a direct message whose readers all have a record, or a GitHub repository whose collaborators all do. They are still held in a group or a channel (nobody lists its members), in a public post, when the record is labelled red or has a seal (`sealed_from`, whoever it names), when any record cannot be read, and when the text has a path or an address under one of its names (`octo-labs/site`), but for the repository the post goes to. A repository named without its owner (“the site repository”) cannot be told from any other word: record its name in acquaint if it must not be said.

To let a name through for good, record who may see it in acquaint: a tier for the person who reads, a link to the project, or a clearance for the organisation or group.

## Sweep: audit what is already published

`check` judges one text before it goes out. `sweep` asks of what already went out: which texts would be flagged now?

```bash
public-text-guard sweep --owner octo --since 2026-11-21 --until 2026-11-25 --author octocat --out sweep-out
# one JSON line of counts by category; units.jsonl and hits.jsonl in sweep-out/
```

It gathers every issue and PR the owners’ accounts created or updated in the window (`gh search`, split by day and throttled, one GraphQL query per item for the body, comments, reviews, review comments and PR commit messages), keeps the author’s texts created in the window in public repos, and scans each with `check`. Every response is cached under `--out/cache`, so a run stopped by a rate limit resumes. `hits.jsonl` holds categories, credential rule names, the URL and a hash of the text, never the text or a matched term. It also flags any user’s home path (`/Users/<anyone>`, `/home/<anyone>`, `/root/...`), and hides commit SHAs and `pass: tests`-style prose from the credential shape. It needs the `gh` CLI, logged in. Rewording flagged texts in place is not part of it: a real credential is a rotation, never an edit. `--out` holds copies of public texts; keep it out of version control.

## History: sweep what a repository already holds

The other commands look at texts, or at what a change adds. `history` reads what is public already: the current files, every commit message, tag message, note and added line of all branches, tags and pull requests, the names of the branches and tags, and with `--package` the newest source package on PyPI, which often ships files nobody thinks of as published.

```bash
public-text-guard history octo/app octo/site --package
public-text-guard history --owner octo        # every public repository of the account, forks aside
# exit 0 nothing found, 1 something found, 2 a repository was not read whole
```

It prints one JSON line per repository, and never the text it found:

```json
{"repo": "octo/app", "status": "whole", "names": "checked", "unread": [], "counts": {"credential": 1},
 "found": {"credential": {"config.py": {"github_token": {"commits": 2, "first": "1a2b3c4d", "current": false}}}}}
```

- A finding is a category, a path and what was found there: the pattern of a credential, `person:` or `org:` and an id for a name of the registry, `text:` and an id for a phrase or a path. With it: how many commits publish it, the first of them, and whether the default branch’s file, read whole as it is now, still shows it.
- The ids are made with a key that stays on this machine. They are the same from one run to the next, so two reports can be compared, and they tell nobody else what they stand for. A path that holds what was found, or a part of a name found in its file, is replaced by an id too, and so is one with a long run of letters and digits, which may be a key. Two limits: a name that only the path holds is seen when its words are apart, or when it has eight letters or more; a short password that is also the name of a file is not recognised there. To see the text itself, open the file on your own machine: `git show 1a2b3c4d:config.py`, or `git show --stat 1a2b3c4d` for the files of a commit when the path is withheld.
- `status` is `whole`, `partial` or `failed` (`unread` says why, the package’s own for the package), `private` or `fork` (left out; a fork you name is read). `names` says whether the registry’s names were looked for: a machine without `acquaint` says `not checked`, and `"counts": {}` there says nothing about names.
- A miss stays public and a false alarm costs a look, so every detector runs and nothing is masked: expect findings in test data and generated files, and sort them by category and path.
- One repository may take 600 seconds (`--seconds`), its clone and its package included. The package comes first, then the current files, then the history from the newest commit back, so when time ran out it is the oldest part that is missing. Count two to three minutes for 80 MB of history; a branch of built documentation is often most of it.
- Each repository is cloned to a temporary folder, one at a time. For one you have on disk, name the checkout (`./app`, with its leading `.`, `/` or `~`): the clone takes its objects from there and is quick, and what you never pushed is not read.
- The lines are kept in `~/.local/state/public-text-guard/history.jsonl` (mode 0600; `--out FILE` for another place, outside any checkout). Run the same command again after an interruption: a repository read whole in the last day is not read again while its branches and tags, the settings and the version of pubcheck are the same. Say `--again` to read it all the same, after new names in the registry or a release with no commit.

What it does not read: issues and pull request texts (`sweep` does), the wiki, release files, older packages, Git LFS content, the names and addresses of commit authors, and GitHub’s trial merges of open pull requests. A binary file is checked by its name only. The history is read by the lines each commit adds, so a sentence whose lines came in separate commits is seen only while the current files hold it. It changes nothing: a credential that was public has to be replaced, whatever becomes of the history. In Python: `pubcheck.history.sweep_history(["octo/app"], package=True)`.

## Diff: check what a pull request adds

A pull request is a set of files, and what it adds is what needs checking. `diff` takes the lines a change adds to each file (and, with `--body`, the PR body), checks each as one text for the target repository, and prints one `path: decision categories` line per text that does not pass, never the text itself.

```bash
public-text-guard diff origin/main --repo octo/app --body pr-body.md
# bad.txt: flag credential        exit 1 on a flag, 2 when something could not be checked, 0 otherwise
```

It checks unattended (fails closed) unless `--attended` says somebody reads the result, which is right on a hosted runner: it has no name registry, so the generic detectors run and a local run covers names. `BASE...HEAD` needs history: in CI check out with `fetch-depth: 0`, and name `BASE` when the default branch is not `main`. In Python: `pubcheck.diff.check_diff(base, repo=..., body=..., attended=...)` returns the findings.

## Pre-push: also what is committed by hand

`check` and `diff` run when an agent or a script asks. To cover a commit made in an editor or a terminal, let git ask, from a `pre-push` hook (one repository’s, or a global `core.hooksPath`):

```bash
#!/bin/sh
public-text-guard pre-push "$1" "$2"
[ $? -eq 10 ] && exit 1
exit 0
```

Only a finding exits 10, so a missing, old or broken install never stops a push.

On a push to a public GitHub repository it reads the added lines, file names and messages of every commit the remote does not have yet (merges and annotated tags too), and stops the push when they hold a registry name, a description of a person or a credential, naming the commit, the file and the category, never the text. Private targets pass. So does a push it could not check, with a note. To publish anyway: `PUBCHECK_PUSH_OK=1 git push`.

## Held posts become desk items

With `hold_repo` set, a held post is filed as an issue in that private repo with the label the desk reads (`hold_label`, default `escalate`): the target, the title, the text (credential-shaped strings redacted) and the categories, so it can be published as is, edited or dropped. The hold repo’s visibility is asked of GitHub just before filing, and nothing is copied to a repo that is not private. The same text held twice is filed once. With no `hold_repo`, the post is still held; only the desk item is missing. A trial gets no desk item either, and is recorded locally: a repository of the `example` account, or a test run, unless `PUBCHECK_HOLD_UNDER_TEST=1`. Where correspond keeps held writes and shows them on an approvals page (with the text masked when a credential was found, through the `card_text` this check gives it), name `pubcheck.correspond:before_send_no_desk` as the check there so a hold is not filed twice (leaving `hold_repo` unset also works when nothing else on the machine files desk items).

## Settings

`~/.config/pubcheck/config.toml` (`$PUBCHECK_CONFIG` names another file), then environment variables, then keyword arguments:

| key                  | env                           | default                                                                                                                             |
|----------------------|-------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| `hold_repo`          | `PUBCHECK_HOLD_REPO`          | unset (no desk item)                                                                                                                |
| `hold_label`         | `PUBCHECK_HOLD_LABEL`         | `escalate`                                                                                                                          |
| `budget_seconds`     | `PUBCHECK_BUDGET_SECONDS`     | `12`                                                                                                                                |
| `private_owner`      | `PUBCHECK_PRIVATE_OWNER`      | unset: the account whose `<owner>/_<name>` repos are private companions                                                             |
| `private_issues`     | `PUBCHECK_PRIVATE_ISSUES`     | unset: where context with no companion goes                                                                                         |
| `private_patterns`   | (config only)                 | none: regexes for private references, such as working folders                                                                       |
| `credential_scanner` | `PUBCHECK_CREDENTIAL_SCANNER` | unset: a gitleaks-compatible scanner to run beside the built-in patterns, e.g. `betterleaks`                                        |
| `review_targets`     | (config only)                 | none: correspond conversations whose every write is held for the owner, e.g. `["github:Some-Client/*"]`                             |
| `house_owners`       | (config only)                 | none: GitHub organisations that are your own, e.g. `["octo"]`; see below                                                            |
| `own_identities`     | (config only)                 | none: your own addresses, e.g. `["github:octo", "email:octo@example.org", "discord:80351110224678912"]`; see below                  |
| `own_organisations`  | (config only)                 | none: GitHub logins of your own organisations, whose names you may write to people acquaint knows (see above), e.g. `["octo-labs"]` |

`review_targets`, `house_owners`, `own_identities` and `own_organisations` must be lists of strings: any other value makes the config invalid, and correspond’s check then holds every write.

`own_identities` says which readers are you, as `channel:address`: on GitHub your login, in an email the address, on another channel the id it gives your account, not a display name or a handle, where correspond lists the readers (it does for a direct chat, not for a Slack channel). An entry with no channel, or with a pattern, makes the config invalid. List only an address that nobody else reads: names are not held back from it.

`house_owners` turns on a fourth audience for correspond writes, besides public, shared and you alone. A private repository owned by one of these organisations, with no outside collaborator and no pending invitation to the repository, is read only by the organisation’s members, who may see references to your own private work. In a house post `private_patterns` and this machine’s paths are not applied, and a private repository of a house owner (or its companion, when `private_owner` is one) is not flagged; a private repository that is not a house owner’s is still held, as are credentials and @mentions. What no house member may see belongs under `review_targets`.

List an organisation only if every member of it, present and future, and every app installed on its repositories may read references to your other private work. Invitations to the organisation itself are not checked (a repository’s are), and a user account listed here never makes a house target. Entries are GitHub logins, compared ASCII case-insensitively; anything else (a pattern, a blank) makes the config invalid.

A write is a house write only when correspond’s audience has scope `org` with every collaborator and invitation listed, and one fresh GitHub GraphQL call (its own 4 s, tried again only when no JSON came back) answers for the repository asked about (not one it was transferred or renamed to) and says private (not internal), owned by an organisation, and zero outside collaborators. Anything less, including a failed or slow call, checks the write as shared, with the check’s full budget. A dry run makes the same call. A write to a would-be house target may wait up to about 4 seconds longer for that call. A review target is always held, whatever its owner.

`credential_scanner` adds the long tail of vendor key formats (betterleaks ships several hundred rules) to the built-in patterns, which stay. The text is piped to `<scanner> stdin` with the report redacted, and live validation is never requested, since checking whether a key works means sending it to its vendor. It runs once per check over the whole post, both by line and with each text on one line (a scanner’s allow comment excuses its own line only), from a neutral folder, and only from an absolute path outside the current folder. A scanner that is missing or fails is logged as a gap: an attended check carries on with the built-in patterns (and says so once on stderr), an unattended one is `unavailable` and holds the text. A held post whose credential only the scanner found is filed without its text, since the redaction patterns cannot find that credential. `credential_scanner_args` (config only) replaces the argument list for a scanner whose flags differ.

## Caches and log

Visibility comes from a cache shared with other tools (`~/.cache/priv/repo_visibility/`), then `gh repo view`. The vocabulary is cached an hour in `~/.cache/public-text-guard/`. Decisions worth keeping go to `~/.local/state/public-text-guard/events.jsonl` (mode 0600): categories, repo, writer, a short hash of the text, an error’s type and an override’s reason; never the text or the matched terms.

## System requirements

`gh` (authenticated) for visibility lookups and desk items; `git` for `diff`, `pre-push` and `history`; `acquaint` for the registry. Without `gh`, visibility is unknown and so public; without `acquaint`, an unattended check is unavailable.


# api.html.md

# API reference

| [`pubcheck`](_autosummary/pubcheck.html.md#module-pubcheck)   | pubcheck: one publication check for every writer.   |
|-----------------------------------------------------------------------------|-----------------------------------------------------|


# _autosummary/pubcheck.html.md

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

Three ways in, one check: [`check()`](_autosummary/pubcheck.html.md#pubcheck.check) in Python, `public-text-guard check` on the
command line (exit 0 pass, 1 flag, 2 unavailable), and
`pubcheck.correspond:before_send` as correspond’s `before_send`.

### Functions

| [`check`](_autosummary/pubcheck.html.md#pubcheck.check)(text, \*[, repo, title, more, ...])          | Check `text` (and `title`) for publication to `repo`; never raises.                    |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| [`check_diff`](_autosummary/pubcheck.html.md#pubcheck.check_diff)([base, repo, repo_dir, body, ...])      | What a change adds, checked for publication to `repo`: the findings (empty: all pass). |
| [`file_hold`](_autosummary/pubcheck.html.md#pubcheck.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.    |
| [`findings`](_autosummary/pubcheck.html.md#pubcheck.findings)(texts, ctx, \*[, detectors])              | `[(category, term)]`, each once, found by `detectors` in any of `texts`.               |

### Classes

| [`Verdict`](_autosummary/pubcheck.html.md#pubcheck.Verdict)(decision[, repo, visibility, ...])   | What the check decided about one text, and why; `to_json()` never holds the text.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|

### *class* pubcheck.Verdict(decision, repo='', visibility='unknown', findings=list(), registry='skipped', unattended=False, destination=None, reason=None, text_hash='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the check decided about one text, and why; [`to_json()`](_autosummary/pubcheck.html.md#pubcheck.Verdict.to_json) never holds the text.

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
[`SHARED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS) run. `audience` says who its readers
are, as [`pubcheck.correspond.disclosure_audience()`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience) writes them (see
[`audience_vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)): the names one of them may not see are
withheld. Without it the readers are unknown, and the names withheld are those a public
reader may not see. It is ignored unless `shared`, and for a `house`.
`house` says the target is private and read only by members of the operator’s own
organisations (the caller has made sure of it, as correspond’s `before_send` does):
it is checked as `shared` is (and implies it), but with
[`HOUSE_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS) (no names, so no registry is needed), and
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
[`look_up_named()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.look_up_named); a caller that has asked already, as
[`pubcheck.diff`](_autosummary/pubcheck.diff.html.md#module-pubcheck.diff) does once for a whole change, passes the private ones as
`named_private` and nothing is asked), and holds a text longer than `MAX_TEXT` as
unavailable.

* **Return type:**
  [`Verdict`](_autosummary/pubcheck.core.html.md#pubcheck.core.Verdict)

### pubcheck.check_diff(base='origin/main', `*`, repo=None, repo_dir=None, body=None, attended=False, head='HEAD', \*\*check_kwargs)

What a change adds, checked for publication to `repo`: the findings (empty: all pass).

`base` is what the change is compared with (`base...head`, run in `repo_dir`,
default the current directory). `body` is a file holding the PR body, checked as one
more text. With neither `repo` nor a `repo_dir` origin that names one, the target
is presumed public. `attended` and the rest are as in `check_texts()`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiffFinding`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.DiffFinding)]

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

| [`base`](_autosummary/pubcheck.base.html.md#module-pubcheck.base)             | What every part of the check shares: the time budget, private files, the settings and the event log.   |
|----------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| [`core`](_autosummary/pubcheck.core.html.md#module-pubcheck.core)             | The check: is this text fit for the repo it is about to be published to?                               |
| [`correspond`](_autosummary/pubcheck.correspond.html.md#module-pubcheck.correspond) | correspond's `before_send` check: the publication check for every write correspond makes.              |
| [`detectors`](_autosummary/pubcheck.detectors.html.md#module-pubcheck.detectors)   | The detectors: what in a text a public reader may not see.                                             |
| [`diff`](_autosummary/pubcheck.diff.html.md#module-pubcheck.diff)             | Check what a change adds: the added lines of each file, plus a PR body, one text at a time.            |
| [`history`](_autosummary/pubcheck.history.html.md#module-pubcheck.history)       | Sweep what a repository already holds: its files, its whole history, its source package.               |
| [`hold`](_autosummary/pubcheck.hold.html.md#module-pubcheck.hold)             | A held post becomes a desk item: an issue in a private repo, labelled for the desk.                    |
| [`named`](_autosummary/pubcheck.named.html.md#module-pubcheck.named)           | Which repositories a text names, the surest to be one first.                                           |
| [`push`](_autosummary/pubcheck.push.html.md#module-pubcheck.push)             | Check what a `git push` publishes, from git's own `pre-push` hook.                                     |
| [`rewrite`](_autosummary/pubcheck.rewrite.html.md#module-pubcheck.rewrite)       | Reword already-published texts a sweep flagged: plan by explicit rules, apply only when told.          |
| [`sdist`](_autosummary/pubcheck.sdist.html.md#module-pubcheck.sdist)           | The newest source package of a project on PyPI, read in memory: each file's path and content.          |
| [`sources`](_autosummary/pubcheck.sources.html.md#module-pubcheck.sources)       | What the check looks up: a repo's visibility, the acquaint registry, private companions.               |
| [`sweep`](_autosummary/pubcheck.sweep.html.md#module-pubcheck.sweep)           | Audit what was already published: gather an account's public texts, scan them with pubcheck.           |


# _autosummary/pubcheck.base.html.md

# pubcheck.base

What every part of the check shares: the time budget, private files, the settings and the event log.

**The budget.** Every lookup (`gh`, `acquaint`, `git`) runs inside one
[`Budget`](_autosummary/pubcheck.base.html.md#pubcheck.base.Budget), so a check decides within its deadline instead of being killed by its
caller. Out of time, a lookup answers `None` (unknown), and the caller decides what
unknown means: presumed public for visibility, unavailable for the registry.

**Settings.** One mapping, read from `~/.config/pubcheck/config.toml`
(`$PUBCHECK_CONFIG` names another file), with environment variables over it, and keyword
arguments over both at each call site. The keys are in [`DFLT_SETTINGS`](_autosummary/pubcheck.base.html.md#pubcheck.base.DFLT_SETTINGS).

**The log.** `~/.local/state/public-text-guard/events.jsonl` (mode 0600,
`$PUBLIC_TEXT_GUARD_STATE_DIR`), one JSON object per decision worth keeping: never the
text and never the matched terms, only the categories, the repo, the writer, a short hash
of the text (so two events about the same text can be paired), an error’s type, and an
override’s reason as its author wrote it.

```pycon
>>> b = Budget(0)
>>> b.run(["true"]) is None  # no time left: no subprocess at all
True
```

### Module Attributes

| [`FINISH_RESERVE`](_autosummary/pubcheck.base.html.md#pubcheck.base.FINISH_RESERVE)       | Seconds a check keeps for itself after its lookups (deciding, logging, exiting), so a caller that kills it at its deadline gets an answer instead.   |
|-----------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`SLOW_CHECK`](_autosummary/pubcheck.base.html.md#pubcheck.base.SLOW_CHECK)           | A check slower than this (seconds) logs what its lookups cost, to find the slow one.                                                                 |
| [`REAP_SECONDS`](_autosummary/pubcheck.base.html.md#pubcheck.base.REAP_SECONDS)         | Seconds to reap a killed lookup (its pipes may be held by a process outside its group).                                                              |
| [`DFLT_SETTINGS`](_autosummary/pubcheck.base.html.md#pubcheck.base.DFLT_SETTINGS)        | The settings and their defaults.                                                                                                                     |
| [`STRING_LIST_SETTINGS`](_autosummary/pubcheck.base.html.md#pubcheck.base.STRING_LIST_SETTINGS) | The settings that must be lists of strings; anything else makes the config "invalid".                                                                |
| [`GITHUB_LOGIN`](_autosummary/pubcheck.base.html.md#pubcheck.base.GITHUB_LOGIN)         | what a `house_owners` or `own_organisations` entry and a house target's owner must be before they are compared.                                      |
| [`OWN_GITHUB_LOGIN`](_autosummary/pubcheck.base.html.md#pubcheck.base.OWN_GITHUB_LOGIN)     | The operator's own login may also be an enterprise's (`octo_acme`) or an app's (`octo-app[bot]`).                                                    |
| [`OWN_IDENTITY`](_autosummary/pubcheck.base.html.md#pubcheck.base.OWN_IDENTITY)         | a channel, a colon, one address (no blank, no pattern).                                                                                              |
| [`SETTINGS_ENV`](_autosummary/pubcheck.base.html.md#pubcheck.base.SETTINGS_ENV)         | config only).                                                                                                                                        |

### Functions

| [`ascii_lower`](_autosummary/pubcheck.base.html.md#pubcheck.base.ascii_lower)(text)                       | `text` with ASCII letters lowercased only: a look-alike never folds into a login.                                             |
|------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| [`cache_dir`](_autosummary/pubcheck.base.html.md#pubcheck.base.cache_dir)()                             | Where the vocabulary and the companion answers are cached.                                                                    |
| [`is_own_identity`](_autosummary/pubcheck.base.html.md#pubcheck.base.is_own_identity)(entry)                  | Whether `entry` is one address with its channel, as `own_identities` lists them.                                              |
| [`log_event`](_autosummary/pubcheck.base.html.md#pubcheck.base.log_event)(\*\*fields)                   | Append one event to the private log; never raises.                                                                            |
| [`settings`](_autosummary/pubcheck.base.html.md#pubcheck.base.settings)([overrides])                   | [`DFLT_SETTINGS`](_autosummary/pubcheck.base.html.md#pubcheck.base.DFLT_SETTINGS), then the config file, then the environment, then `overrides`. |
| [`text_hash`](_autosummary/pubcheck.base.html.md#pubcheck.base.text_hash)(\*texts)                      | A short hash of the texts: pairs log events and desk items without copying the text.                                          |
| [`write_private`](_autosummary/pubcheck.base.html.md#pubcheck.base.write_private)(path, text, \*[, append]) | Write `text` to `path` with mode 0600, in a 0700 folder (atomically unless appending).                                        |

### Classes

| [`Budget`](_autosummary/pubcheck.base.html.md#pubcheck.base.Budget)([seconds])   | One deadline shared by every lookup of a check, and a record of what each lookup cost.   |
|----------------------------------------------------------------------|------------------------------------------------------------------------------------------|

### *class* pubcheck.base.Budget(seconds=12.0)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

One deadline shared by every lookup of a check, and a record of what each lookup cost.

`lookups` holds `(label, seconds, outcome)` per lookup, `outcome` one of `ok`,
`failed`, `timeout` or `skipped` (no time left); the label is the program’s
name only, never an argument (one could carry a path or the text).

#### left(cap=8.0)

Seconds a lookup may take: `cap`, or what is left of the budget when less.

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

#### report()

The lookups as JSON-ready rows `[label, seconds, outcome]`.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)]

#### run(argv, `*`, cap=8.0, stdin=None, env=None, cwd=None)

`subprocess.run` within the budget; `None` when out of time or on failure.

The lookup runs in its own process group, and running out of time kills the whole
group: a program that started helpers of its own leaves none behind, still holding
the machine, once the check has given up on it. The trade-off: a caller that kills the check
itself (rather than giving it a `--deadline`) does not reach a lookup in flight,
which runs on until its own end.

#### *property* strained *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Whether a lookup ran out of time or was skipped for lack of it.

### pubcheck.base.DFLT_SETTINGS *= {'budget_seconds': 12.0, 'credential_scanner': None, 'hold_label': 'escalate', 'hold_repo': None, 'house_owners': (), 'own_identities': (), 'own_organisations': (), 'private_issues': None, 'private_owner': None, 'private_patterns': (), 'review_targets': ()}*

The settings and their defaults. Everything that names the operator’s own repos or
folders is unset by default and lives in their config file, never in this code:

- `hold_repo`: the private repo where a held post becomes a desk item (unset: no item
  is filed; it must be private, or nothing is copied there);
- `hold_label`: the label the desk reads;
- `private_owner`: the account whose `<owner>/_<name>` repos are private companions
  (a reference to one is private, and a flag points at the target’s companion);
- `private_issues`: the private repo for context that has no companion;
- `private_patterns`: more regexes for private references (working folders, the
  layout of the operator’s machines), on top of this machine’s home folder;
- `credential_scanner`: an external secret scanner to run beside the built-in
  credential patterns, e.g. `betterleaks` (unset: none is run). See
  [`pubcheck.detectors.scanner_credential()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.scanner_credential).

### pubcheck.base.FINISH_RESERVE *= 1.0*

Seconds a check keeps for itself after its lookups (deciding, logging, exiting), so a
caller that kills it at its deadline gets an answer instead.

### pubcheck.base.GITHUB_LOGIN *= re.compile('[A-Za-z0-9](?:[A-Za-z0-9-]\*[A-Za-z0-9])?', re.ASCII)*

what a `house_owners` or
`own_organisations` entry and a house target’s owner must be before they are compared.

* **Type:**
  A GitHub login (ASCII letters, digits, inner hyphens)

### pubcheck.base.OWN_GITHUB_LOGIN *= re.compile('[A-Za-z0-9](?:[A-Za-z0-9_-]\*[A-Za-z0-9])?(?:\\\\[bot\\\\])?', re.ASCII)*

The operator’s own login may also be an enterprise’s (`octo_acme`) or an app’s
(`octo-app[bot]`).

### pubcheck.base.OWN_IDENTITY *= re.compile('([a-z][a-z0-9_-]\*):([^\\\\s\*?]+)', re.ASCII)*

a channel, a colon, one address (no blank, no pattern).

* **Type:**
  An `own_identities` entry

### pubcheck.base.REAP_SECONDS *= 0.2*

Seconds to reap a killed lookup (its pipes may be held by a process outside its group).

### pubcheck.base.SETTINGS_ENV *= {'budget_seconds': 'PUBCHECK_BUDGET_SECONDS', 'credential_scanner': 'PUBCHECK_CREDENTIAL_SCANNER', 'hold_label': 'PUBCHECK_HOLD_LABEL', 'hold_repo': 'PUBCHECK_HOLD_REPO', 'private_issues': 'PUBCHECK_PRIVATE_ISSUES', 'private_owner': 'PUBCHECK_PRIVATE_OWNER'}*

config only).

* **Type:**
  The environment variable that overrides each setting (`private_patterns`

### pubcheck.base.SLOW_CHECK *= 3.0*

A check slower than this (seconds) logs what its lookups cost, to find the slow one.

### pubcheck.base.STRING_LIST_SETTINGS *= ('review_targets', 'house_owners', 'own_identities', 'own_organisations')*

The settings that must be lists of strings; anything else makes the config “invalid”.

### pubcheck.base.ascii_lower(text)

`text` with ASCII letters lowercased only: a look-alike never folds into a login.

```pycon
>>> ascii_lower("Acme"), ascii_lower("Korg") == "korg"
('acme', False)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.base.cache_dir()

Where the vocabulary and the companion answers are cached.

* **Return type:**
  [`Path`](https://docs.python.org/3/library/pathlib.html#pathlib.Path)

### pubcheck.base.is_own_identity(entry)

Whether `entry` is one address with its channel, as `own_identities` lists them.

```pycon
>>> [is_own_identity(e) for e in ("github:octo", "email:octo@example.org", "slack:U0123")]
[True, True, True]
>>> [is_own_identity(e) for e in ("octo", "github:@octo", "email:octo", "email:*@example.org")]
[False, False, False, False]
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.base.log_event(\*\*fields)

Append one event to the private log; never raises.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.base.settings(overrides=None)

[`DFLT_SETTINGS`](_autosummary/pubcheck.base.html.md#pubcheck.base.DFLT_SETTINGS), then the config file, then the environment, then `overrides`.

```pycon
>>> settings({"hold_repo": "me/_desk"})["hold_repo"]
'me/_desk'
```

`config_status` says whether the file was read (`"ok"`) or why not (`"absent"`,
`"redirected-missing"` when `$PUBCHECK_CONFIG` names a file that is not there,
`"unreadable"`, `"invalid"`): a setting that fails closed must not read a broken
file as an empty one. `"absent"` (no file anywhere, a user who never configured
pubcheck) is told apart from the others so a caller can choose.

The settings of [`STRING_LIST_SETTINGS`](_autosummary/pubcheck.base.html.md#pubcheck.base.STRING_LIST_SETTINGS) must be lists of strings: any other
value (a string, which would split into letters) makes `config_status`
`"invalid"` and the setting empty, so a caller that fails closed holds everything.
All but `review_targets` are stripped; the entries of `house_owners` and
`own_organisations` must then be GitHub logins ([`GITHUB_LOGIN`](_autosummary/pubcheck.base.html.md#pubcheck.base.GITHUB_LOGIN)), those of
`own_identities` addresses with their channel ([`is_own_identity()`](_autosummary/pubcheck.base.html.md#pubcheck.base.is_own_identity)).

```pycon
>>> settings({"house_owners": [" octo "]})["house_owners"]
('octo',)
>>> settings({"house_owners": "octo"})["config_status"]
'invalid'
>>> settings({"house_owners": ["octo/*"]})["config_status"]
'invalid'
>>> settings({"own_identities": ["octo@example.org"]})["config_status"]
'invalid'
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.base.text_hash(\*texts)

A short hash of the texts: pairs log events and desk items without copying the text.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.base.write_private(path, text, `*`, append=False)

Write `text` to `path` with mode 0600, in a 0700 folder (atomically unless appending).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/pubcheck.core.html.md

# pubcheck.core

The check: is this text fit for the repo it is about to be published to?

[`check()`](_autosummary/pubcheck.core.html.md#pubcheck.core.check) is the one entry point every writer calls (the Claude Code hook through the
CLI, correspond’s `before_send`, hatchway through the CLI). It answers a [`Verdict`](_autosummary/pubcheck.core.html.md#pubcheck.core.Verdict):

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
checks it with [`SHARED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS), which leave out what such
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
[`HOUSE_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS) (another owner’s private repositories,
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

| [`HINTS`](_autosummary/pubcheck.core.html.md#pubcheck.core.HINTS)   | One line per category, for the author who has to reword.   |
|----------------------------------------------------------|------------------------------------------------------------|

### Functions

| [`check`](_autosummary/pubcheck.core.html.md#pubcheck.core.check)(text, \*[, repo, title, more, ...])      | Check `text` (and `title`) for publication to `repo`; never raises.                                                                                  |
|-------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`destination`](_autosummary/pubcheck.core.html.md#pubcheck.core.destination)(repo, cache, \*, budget[, config]) | Where the private context goes: the repo's private companion, else `private_issues`.                                                                 |
| [`detector_context`](_autosummary/pubcheck.core.html.md#pubcheck.core.detector_context)(repo, \*, conf, cache, vocab) | What the detectors know of a post to the public repository `repo`: from the settings `conf`, the visibility `cache` and the registry's rows `vocab`. |

### Classes

| [`Verdict`](_autosummary/pubcheck.core.html.md#pubcheck.core.Verdict)(decision[, repo, visibility, ...])   | What the check decided about one text, and why; `to_json()` never holds the text.   |
|-----------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|

### pubcheck.core.HINTS *= {'credential': 'carries a credential-shaped string (a token, a key, a password in a URL)', 'mention': '@mentions someone, which notifies them: posting it is messaging them', 'owner-relation': 'relays the owner\\'s own preferences, corrections or relations ("the operator stated", "my agents")', 'person-profile': 'describes a real person in detail (family, age, home, tastes): invent one instead', 'private-doc-ref': 'points a reader at a private document (a digest, notes, a tracker) they cannot open', 'private-ref': 'points at a private repo, working folder or local path', 'registry': "names a person or org from the owner's acquaint records that its readers may not see", 'session-link': 'carries a Claude session link (strip it)'}*

One line per category, for the author who has to reword.

### *class* pubcheck.core.Verdict(decision, repo='', visibility='unknown', findings=list(), registry='skipped', unattended=False, destination=None, reason=None, text_hash='')

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

What the check decided about one text, and why; [`to_json()`](_autosummary/pubcheck.core.html.md#pubcheck.core.Verdict.to_json) never holds the text.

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
[`SHARED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS) run. `audience` says who its readers
are, as [`pubcheck.correspond.disclosure_audience()`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience) writes them (see
[`audience_vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)): the names one of them may not see are
withheld. Without it the readers are unknown, and the names withheld are those a public
reader may not see. It is ignored unless `shared`, and for a `house`.
`house` says the target is private and read only by members of the operator’s own
organisations (the caller has made sure of it, as correspond’s `before_send` does):
it is checked as `shared` is (and implies it), but with
[`HOUSE_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS) (no names, so no registry is needed), and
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
[`look_up_named()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.look_up_named); a caller that has asked already, as
[`pubcheck.diff`](_autosummary/pubcheck.diff.html.md#module-pubcheck.diff) does once for a whole change, passes the private ones as
`named_private` and nothing is asked), and holds a text longer than `MAX_TEXT` as
unavailable.

* **Return type:**
  [`Verdict`](_autosummary/pubcheck.core.html.md#pubcheck.core.Verdict)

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


# _autosummary/pubcheck.correspond.html.md

# pubcheck.correspond

correspond’s `before_send` check: the publication check for every write correspond makes.

Set it once at the top of correspond’s config file (`~/.config/correspond/config.toml`):

```default
before_send = "pubcheck.correspond:before_send"
```

(or `"pubcheck.correspond:before_send_no_desk"`, the same check without a desk item.)

For a write whose audience is **public** (correspond resolves an unknown audience to
public), it runs [`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check) on the draft’s title and text, unattended: a
correspond write has nobody reading it before it goes out, so @mentions are held and an
unavailable check holds too (fail closed). Assignees and the `notify` list notify people,
so they hold as mentions; labels, a milestone, a discussion category and attachment names
are checked with the text.

A **shared** audience (a group, an organisation, or named readers that include someone
other than the operator, such as a private repository with outside collaborators) is
checked the same way with the shared detectors (`check(..., shared=True)`): credentials,
session links, the operator’s other private work and paths, @mentions, and names of people
and organisations that one of its readers may not see ([`disclosure_audience()`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience): the
readers correspond listed are judged one by one, the others as strangers or at their
organisation’s recorded clearance). Only an
audience of the operator alone (their own devices, a private repository nobody else
reads) passes unchanged.

**House targets.** A private repository of one of the operator’s own organisations, read
only by that organisation’s members, is a fourth audience: they may see references to the
operator’s own private work, so only a private repository of another owner (a client’s),
credentials and @mentions are held (`check(..., shared=True, house=True)`; in a house
post `private_patterns` and this machine’s paths are not applied). The `house_owners`
setting lists the GitHub organisations that are the operator’s own (ASCII
case-insensitive; empty, the default, turns this off). List an organisation only if every
member of it, present and future, and every app installed on its repositories may read
references to the operator’s other private work: invitations to the organisation itself
are not checked (a repository’s are), and a user account listed there never makes a house
target. What no house member may see belongs under `review_targets`. A shared write is a
house write only when, checked in this order, cheapest first:

1. it is not to a review target, and the config is not unknown (those are held as above);
2. it is a `github:` conversation whose owner is a GitHub login in `house_owners`;
3. correspond’s audience has scope `org` (a user’s repository is never one: every other
   reader of it is an outsider), with no pending invitation among its readers and no
   collaborators or invitations it could not list;
4. a fresh GitHub answer ([`pubcheck.sources.repo_readership()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.repo_readership), one GraphQL call with
   its own `HOUSE_LOOKUP_SECONDS`, tried twice only when no JSON came back) is for the
   repository asked about (not one it was transferred or renamed to), and says it is
   private (not internal), owned by an organisation, with no outside collaborator.

It fails closed: any condition that does not hold or cannot be known (no `gh`, a failed
or slow call, an account that may not count collaborators, an error in the lookup) leaves
the write checked as shared, with the check’s full budget. A dry run makes this one read,
as it makes the audience lookup, so that its plan predicts the real verdict.

A held write raises `correspond.errors.NeedsApproval` with the categories (never the
text) in its details. On a real send, not a dry run, the held post also becomes a desk
item ([`pubcheck.hold.file_hold()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.file_hold)), whose URL is in the details as `desk_item`
(left out when no `hold_repo` is configured, since then there is no desk item to point at).
[`make_before_send()`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.make_before_send) builds a check with other settings or another `hold`.

**Approval pages.** The caller may keep a held write and show it for the owner’s
approval, as a card with its text. When that text must not be shown as is (a credential
was found), this check sets `card_text` on the raised `NeedsApproval`: the text as a
desk item would show it ([`pubcheck.hold.shown_text()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.shown_text)). It is an attribute of the
exception, never a key of its details, which are copied into plans and logs. On a machine
where held writes are shown on an approvals page, name `pubcheck.correspond:before_send_no_desk`
as the check there, so a hold is not filed twice (leaving `hold_repo` unset also works when
nothing else on the machine files desk items).

**Review targets.** A conversation listed in the `review_targets` setting (fnmatch
patterns, case-insensitive, e.g. `"github:Some-Client/*"`: a client’s repositories,
whose issues are a channel to the client) has every write held for the owner, whatever
its audience and whatever the check found, so nothing an agent drafted reaches that
reader before the owner did.

The setting fails closed: when the config file is unreadable, invalid or
redirected to a file that is not there, the review targets are unknown, so **every** write
is held (no file at all, where nobody configured pubcheck, is an empty setting). The text of a review
target’s hold is copied into the hold repo only when that repo has no outside
collaborators and no teams; otherwise the desk item names only the target and the key and
the text stays in the local store. The hold is logged as an `owner-review` event. To
publish a held post as it is, `public-text-guard accept KEY` (the key is on the desk
item) **in a terminal** (it refuses without a TTY, so the agent whose post was held cannot
approve it), then send the same post again: the approval is bound to the target and the
exact text, used once, and a reworded post is held again. A process of the owner’s own
user with a pseudo-terminal could still run it; a signed approval would close that.

Not covered: the contents of attached files (the check reads prose, not files).

### Module Attributes

| [`UNLISTED`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.UNLISTED)                                      | correspond's reader class for a GitHub repository whose collaborators it could not list (its own constant when correspond is importable, this copy otherwise).   |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`UNLISTED_INVITES`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.UNLISTED_INVITES)                              | The same for invitations it could not list (an invited person reads once they accept).                                                                           |
| [`INTERNAL`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.INTERNAL)                                      | In the reader class of a GitHub repository every organisation of an enterprise reads.                                                                            |
| [`LIST`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.LIST)                                          | correspond's `widening` flag of an email to what may be a mailing list.                                                                                          |
| [`PENDING`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.PENDING)                                       | correspond's `authority` of a reader who was invited and has not accepted yet.                                                                                   |
| [`HOUSE_LOOKUP_SECONDS`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.HOUSE_LOOKUP_SECONDS)                          | Seconds the house readership lookup may take (at most the configured budget); the check that follows keeps its own full budget, whatever the lookup did.         |
| [`CREDENTIAL`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.CREDENTIAL)                                    | The category of a credential finding, the built-in patterns' or the external scanner's.                                                                          |
| [`before_send`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.before_send)(ref, draft, audience, \*[, ...])  | The check correspond's config names: `before_send = "pubcheck.correspond:before_send"`.                                                                          |
| [`before_send_no_desk`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.before_send_no_desk)(ref, draft, audience, \*) | The same check for a caller that shows held writes itself (an approvals page): `before_send = "pubcheck.correspond:before_send_no_desk"`.                        |

### Functions

| [`before_send`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.before_send)(ref, draft, audience, \*[, ...])     | The check correspond's config names: `before_send = "pubcheck.correspond:before_send"`.                                                                                                                                                                                                                                         |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`before_send_no_desk`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.before_send_no_desk)(ref, draft, audience, \*)    | The same check for a caller that shows held writes itself (an approvals page): `before_send = "pubcheck.correspond:before_send_no_desk"`.                                                                                                                                                                                       |
| [`card_text`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.card_text)(verdict, text[, title])                | What an approvals card may show in place of a held draft's text, or `None` when the text may be shown as is (no credential was found).                                                                                                                                                                                          |
| [`disclosure_audience`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience)(target, audience, \*[, ...]) | `audience` as the record [`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check) takes, so that a reader nobody could list, or may not know, is never assumed cleared.                                                                                                                                 |
| [`is_house_readership`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.is_house_readership)(facts, slug)                 | Whether a [`pubcheck.sources.repo_readership()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.repo_readership) answer for `slug` makes a house target: about `slug` itself (GitHub follows a transfer or a rename to another owner), private (not internal), owned by an organisation, no outside collaborator. |
| [`make_before_send`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.make_before_send)(\*[, config, hold, check, ...]) | A correspond `before_send` check; `config` overrides pubcheck's settings (`hold_repo`…).                                                                                                                                                                                                                                        |
| [`review_target`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.review_target)(target, patterns)                  | The first of `patterns` that `target` (a correspond reference) matches, or `""`.                                                                                                                                                                                                                                                |

### pubcheck.correspond.CREDENTIAL *= 'credential'*

The category of a credential finding, the built-in patterns’ or the external scanner’s.

### pubcheck.correspond.HOUSE_LOOKUP_SECONDS *= 4.0*

Seconds the house readership lookup may take (at most the configured budget); the check
that follows keeps its own full budget, whatever the lookup did.

### pubcheck.correspond.INTERNAL *= '(internal visibility)'*

In the reader class of a GitHub repository every organisation of an enterprise reads.

### pubcheck.correspond.LIST *= 'list_expansion'*

correspond’s `widening` flag of an email to what may be a mailing list.

### pubcheck.correspond.PENDING *= 'pending invitation'*

correspond’s `authority` of a reader who was invited and has not accepted yet.

### pubcheck.correspond.UNLISTED *= 'collaborators and team members the gh account cannot list'*

correspond’s reader class for a GitHub repository whose collaborators it could not
list (its own constant when correspond is importable, this copy otherwise).

### pubcheck.correspond.UNLISTED_INVITES *= 'invitations to the repository that the gh account cannot list (an invited person reads it once they accept)'*

The same for invitations it could not list (an invited person reads once they accept).

### pubcheck.correspond.before_send(ref, draft, audience, `*`, operation='send', dry_run=False, message_id=None, \*\*context)

The check correspond’s config names: `before_send = "pubcheck.correspond:before_send"`.

### pubcheck.correspond.before_send_no_desk(ref, draft, audience, `*`, operation='send', dry_run=False, message_id=None, \*\*context)

The same check for a caller that shows held writes itself (an approvals page):
`before_send = "pubcheck.correspond:before_send_no_desk"`. A hold files no desk item,
whatever `hold_repo` says, so one hold is in one place.

### pubcheck.correspond.card_text(verdict, text, title=None)

What an approvals card may show in place of a held draft’s text, or `None` when
the text may be shown as is (no credential was found).

With a credential found, it is the text as a desk item would show it
([`pubcheck.hold.shown_text()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.shown_text): redacted, or withheld whole when the external
scanner found it). The title is not part of it (the caller shows the title itself),
but a credential-shaped title withholds the whole text too, rather than trusting what
else the patterns would have found.

```pycon
>>> token = "ghp_" + "A1" * 18
>>> v = Verdict("flag", findings=[("credential", "github_token")])
>>> card_text(v, "use " + token)
'use [credential redacted: github_token]'
>>> card_text(v, "fine", title="about " + token) == WITHHELD
True
>>> card_text(Verdict("flag", findings=[("mention", "@octocat")]), "hi @octocat") is None
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.correspond.disclosure_audience(target, audience, `*`, draft=None, operator=None, own_identities=())

`audience` as the record [`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check) takes, so that a reader nobody
could list, or may not know, is never assumed cleared.

- The scope is kept, except that it becomes `public` (every unlisted reader a
  stranger) when a `named` audience, or a GitHub repository, has readers correspond
  could not list, or the draft goes to an address the audience does not have. A
  group’s or an organisation’s unlisted members are judged at the clearance recorded
  for it.
- A reader of an email this draft does not go to (an earlier draft’s copy) is left out.
- `operator` (the GitHub login of `private_owner`) and `own_identities`
  (`channel:address`, the setting) are marked `is_self`, listed or
  not: nothing is held back from them, and their own name is on the post anyway.
- `readers_know_each_other` lets the readers’ own names through. It is false when one
  is hidden from the others (a Bcc address but the operator’s, an invitation not
  accepted yet), or when
  the scope became `public`: a reader nobody could list may not know them either.

```pycon
>>> R = lambda **kw: type("R", (), {"channel": "github", "native_id": "1", **kw})()
>>> A = lambda **kw: type("A", (), {"scope": "org", "classes": (), **kw})()
>>> d = disclosure_audience("github:acme/app#1", A(readers=[R(handle="Me"), R(handle="ada")]), operator="me")
>>> d["scope"], [(r["handle"], r["is_self"]) for r in d["readers"]], d["readers_know_each_other"]
('org', [('Me', True), ('ada', False)], True)
>>> d = disclosure_audience("github:acme/app#1", A(readers=[R(handle="ada")], classes=[UNLISTED]))
>>> d["scope"], d["readers_know_each_other"]
('public', False)
>>> d = disclosure_audience("github:acme/app#1", A(readers=[R(handle="ada", authority=PENDING)]))
>>> d["readers_know_each_other"]
False
>>> mail = [R(channel="email", native_id=f"{n}@example.org") for n in ("ada", "me")]
>>> d = disclosure_audience("email:ada@example.org", A(scope="named", readers=mail),
...     own_identities=["email:me@example.org"])
>>> [(r["native_id"], r["is_self"]) for r in d["readers"]]
[('ada@example.org', False), ('me@example.org', True)]
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.correspond.is_house_readership(facts, slug)

Whether a [`pubcheck.sources.repo_readership()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.repo_readership) answer for `slug` makes a house
target: about `slug` itself (GitHub follows a transfer or a rename to another owner),
private (not internal), owned by an organisation, no outside collaborator.

```pycon
>>> f = {"name_with_owner": "acme/vault", "visibility": "PRIVATE",
...      "in_organization": True, "outside_collaborators": 0}
>>> is_house_readership(f, "Acme/vault"), is_house_readership(f, "other/vault")
(True, False)
>>> is_house_readership({**f, "visibility": "INTERNAL"}, "acme/vault")
False
>>> is_house_readership(None, "acme/vault")
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.correspond.make_before_send(\*, config=None, hold=<function file_hold>, check=<function check>, readership=<function repo_readership>)

A correspond `before_send` check; `config` overrides pubcheck’s settings (`hold_repo`…).

`readership` answers who may read a repository (`repo_readership(slug, *, budget)`),
asked only for a would-be house target, dry run or not, within its own
`HOUSE_LOOKUP_SECONDS`; an error in it is no answer (not house).

* **Return type:**
  [`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)[[`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis), [`None`](https://docs.python.org/3/builtins/constants.html#None)]

### pubcheck.correspond.review_target(target, patterns)

The first of `patterns` that `target` (a correspond reference) matches, or `""`.

```pycon
>>> review_target("github:Some-Client/app#12", ["github:some-client/*"])
'github:some-client/*'
>>> review_target("github:me/app#12", ["github:some-client/*"])
''
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/pubcheck.detectors.html.md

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
  its bare name when that name is distinctive ([`private_repo_names()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.private_repo_names); the setting
  `public_names` lists names that are public anyway), a private companion
  (`<private_owner>/_<name>`), this machine’s home folder, and the operator’s
  `private_patterns` (`ctx["private_patterns"]`, from the settings);
- `private-doc-ref`: a pointer to something only the owner can open (“see the owner
  digest”, “in the private notes”, “the internal tracker”);
- `session-link`: `claude.ai/code/session_…` (not on commits, whose session links a
  commit hook strips);
- `credential`: a credential-shaped string (`openloops.egress.find_credentials()`),
  and, when the operator sets `credential_scanner`, what that external scanner finds
  ([`scanner_credential()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.scanner_credential));
- `person-profile`: a passage that describes a person: several different kinds of
  personal detail (a relative, an age, where they were born or live, school or friends,
  what they like, their name) close together. It needs no registry, so it sees somebody
  nobody recorded; one detail alone never counts ([`person_profile()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.person_profile));
- `mention`: an `@login` or `@org/team` outside code, which notifies a person:
  sending it is messaging them. Only in [`UNATTENDED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.UNATTENDED_DETECTORS), since an attended
  author chose to notify.

A **shared** target (private, but read by others than the operator: outside collaborators,
an organisation) gets [`SHARED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS): its readers may see the work they share, so
`owner-relation` does not run. `registry` runs on the names at least one of its readers
may not see (another client’s, say), never the target’s own organisation’s. `private-ref` still
runs in full: any other private repo, even one of the same owner, may have readers the
target’s do not (outside collaborators read one repository, not the organisation).
If the target is later made public, what was posted to it was checked only this far.

A **house** target (a private repository of one of the operator’s own organisations, with
no outside collaborator and no pending invitation) gets [`HOUSE_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS):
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

| [`MIN_BARE_NAME_LEN`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.MIN_BARE_NAME_LEN)    | A private repo's bare name (no owner) shorter than this is too likely to be a word.                                                                                                                                                         |
|-----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`PRIVATE_DOC`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.PRIVATE_DOC)          | A public text that sends its reader to something only the owner can open.                                                                                                                                                                   |
| [`PROFILE_SIGNALS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.PROFILE_SIGNALS)      | The kinds of detail a description of a person is made of.                                                                                                                                                                                   |
| [`PROFILE_KINDS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.PROFILE_KINDS)        | How many kinds of detail, within how many characters, make a description.                                                                                                                                                                   |
| [`SCANNER_ARGS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SCANNER_ARGS)         | The arguments of a gitleaks-compatible scanner's `stdin` command (betterleaks 1.x and gitleaks 8 share them): a JSON report on stdout, the secret redacted, exit 0 on a find.                                                               |
| [`SCANNER_ENV_DROPPED`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SCANNER_ENV_DROPPED)  | Environment variables that would switch a scanner's live validation on; never passed.                                                                                                                                                       |
| [`SCANNER_TIMEOUT`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SCANNER_TIMEOUT)      | Seconds the scanner may take, within what is left of the check's budget.                                                                                                                                                                    |
| [`DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.DETECTORS)            | the seam is this tuple.                                                                                                                                                                                                                     |
| [`UNATTENDED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.UNATTENDED_DETECTORS) | nobody chose to notify that person.                                                                                                                                                                                                         |
| [`SHARED_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.SHARED_DETECTORS)     | what such readers may not see.                                                                                                                                                                                                              |
| [`HOUSE_DETECTORS`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.HOUSE_DETECTORS)      | For a house target (private, read only by members of the operator's own organisations): they may see references to the operator's own private work, not another owner's private repository (`private_ref` is house-aware) nor a credential. |

### Functions

| [`credential`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.credential)(text, ctx)                    | Credential-shaped strings, named by pattern; the secret itself is never returned.                      |
|-------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| [`dictionary_words`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.dictionary_words)()                       | Lowercased words of the system dictionary; empty when the machine has none.                            |
| [`findings`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.findings)(texts, ctx, \*[, detectors])    | `[(category, term)]`, each once, found by `detectors` in any of `texts`.                               |
| [`is_common`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.is_common)(word)                          | A stop word or a dictionary word (any case).                                                           |
| [`is_scanner_finding`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.is_scanner_finding)(finding)              | True for a credential an external scanner found (its term is `<scanner>:<rule>`).                      |
| [`mention`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.mention)(text, ctx)                       | `@login` and `@org/team` outside code spans and blocks: each notifies someone.                         |
| [`names_term`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.names_term)(text, term)                   | Whether `text` has `term` as [`registry()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.registry) looks for it. |
| [`owner_relation`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.owner_relation)(text, ctx)                | Phrases that relay the owner's own preferences, corrections or relations.                              |
| [`person_profile`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.person_profile)(text, ctx)                | A passage or a record that describes a person: several kinds of detail close together.                 |
| [`private_doc_ref`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.private_doc_ref)(text, ctx)               | References to a private artefact: "see the owner digest", "in the private notes".                      |
| [`private_ref`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.private_ref)(text, ctx)                   | Private repos, companions, the operator's private patterns and this machine's paths.                   |
| [`private_repo_names`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.private_repo_names)(private_slugs[, ...]) | Bare names of private repos distinctive enough to flag without their owner.                            |
| [`registry`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.registry)(text, ctx)                      | The registry's terms for this repo (`ctx["terms"]`) found in the text.                                 |
| [`scanner_credential`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.scanner_credential)(text, ctx)            | What an external secret scanner finds, named `<scanner>:<rule id>`.                                    |
| [`session_link`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.session_link)(text, ctx)                  | Claude session links (not on commits, whose session links a commit hook strips).                       |

### Exceptions

| [`ScannerUnavailable`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.ScannerUnavailable)   | A configured scanner did not run; an unattended check must not pass without it.   |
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
which `ctx["terms"]` leaves out ([`pubcheck.sources.audience_vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)).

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
to [`pubcheck.hold.redact()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.redact).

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

Whether `text` has `term` as [`registry()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.registry) looks for it.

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

A name counts (a leading `_` stripped) when it is at least [`MIN_BARE_NAME_LEN`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.MIN_BARE_NAME_LEN)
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
vendor formats to the built-in [`credential()`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.credential), which stays.

It runs once per check, over every text of the post together (`whole_batch`), by line
and on one line without the lines an allow comment excuses. The text goes on
stdin, never in argv; the report is redacted; validation is never asked for; the
scanner runs from a neutral folder, so a repo’s own scanner config is not read, and
only from an absolute path outside the current folder.

A scanner that is missing, fails or runs out of time is a gap, logged every time. An
attended check carries on with the built-in patterns (and says so once on stderr);
an **unattended** one raises [`ScannerUnavailable`](_autosummary/pubcheck.detectors.html.md#pubcheck.detectors.ScannerUnavailable), so the check is
`unavailable` and the text is held, as any other lookup that cannot be made.

```pycon
>>> scanner_credential("AKIA...", {})  # no scanner configured
[]
```

### pubcheck.detectors.session_link(text, ctx)

Claude session links (not on commits, whose session links a commit hook strips).


# _autosummary/pubcheck.diff.html.md

# pubcheck.diff

Check what a change adds: the added lines of each file, plus a PR body, one text at a time.

A pull request to a public repository is a set of files, and what it adds is what needs
checking. [`added_lines()`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.added_lines) reads the lines a diff adds, by file; [`check_diff()`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.check_diff)
passes each file’s added lines (cut into chunks the check accepts) and the body through
[`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check), and returns one [`DiffFinding`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.DiffFinding) per text that does not pass,
naming where and which categories, never the text itself.

```pycon
>>> from pubcheck.diff import format_finding, DiffFinding
>>> format_finding(DiffFinding("a.py", "flag", ["credential"]))
'a.py: flag credential'
```

### Module Attributes

| [`BODY`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.BODY)                    | The place name of the PR body among the checked texts.                                         |
|--------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`CHUNK`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.CHUNK)                   | Characters per check; below `MAX_TEXT` (longer texts are held unchecked) with room for `more`. |
| [`NAMED_LOOKUPS_IN_CHANGE`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.NAMED_LOOKUPS_IN_CHANGE) | The most repositories one unattended change is looked up for, and the seconds it takes.        |

### Functions

| [`added_lines`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.added_lines)([base, repo_dir, head])               | The lines a diff from `base` adds, by file (everything but deletions; renames count as adds).   |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| [`check_diff`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.check_diff)([base, repo, repo_dir, body, ...])     | What a change adds, checked for publication to `repo`: the findings (empty: all pass).          |
| [`check_texts`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.check_texts)(texts, \*[, repo, repo_dir, ...])     | Check each text of `texts` (lines by place) and return the findings, in place order.            |
| [`chunks`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.chunks)(lines, \*[, size])                         | `lines` joined into texts of at most about `size` characters, never splitting a line.           |
| [`exit_code`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.exit_code)(findings)                               | The exit code of a set of findings: 0 none, 1 a flag, 2 something could not be checked.         |
| [`format_finding`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.format_finding)(finding)                           | `path: decision categories`: the line a caller prints for one finding.                          |
| [`resolve_target`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.resolve_target)(repo, repo_dir, \*, attended, ...) | `(repo, repo_dir, public)` for the checks of one change: the target is asked once.              |

### Classes

| [`DiffFinding`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.DiffFinding)(where, decision[, categories, ...])   | One text of a change that did not pass: where, the decision and the categories.   |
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
is presumed public. `attended` and the rest are as in [`check_texts()`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.check_texts).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiffFinding`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.DiffFinding)]

### pubcheck.diff.check_texts(texts, `*`, repo=None, repo_dir=None, attended=False, check=None, chunk_size=60000, \*\*check_kwargs)

Check each text of `texts` (lines by place) and return the findings, in place order.

`attended` says somebody reads the result (a hosted runner has no name registry, so
the generic detectors run and a missing registry does not hold): otherwise the check
runs unattended and fails closed. `check` is the check function (default
[`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check)); `check_kwargs` go to it (`surface=`, `budget=`…).

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`DiffFinding`](_autosummary/pubcheck.diff.html.md#pubcheck.diff.DiffFinding)]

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

Mirrors what [`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check) does per call (origin of `repo_dir` when no
`repo`; a fresh GitHub lookup when unattended, the shared cache when attended), so
that N chunks make one lookup, not N. A target that cannot be named stays as given
(`public` None); an unknown visibility is public, as in [`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check).


# _autosummary/pubcheck.history.html.md

# pubcheck.history

Sweep what a repository already holds: its files, its whole history, its source package.

[`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check) judges a text before it goes out and [`pubcheck.push`](_autosummary/pubcheck.push.html.md#module-pubcheck.push) what a push
adds. This looks at what is public already: for each repository every commit message, tag
message and added line that GitHub serves (all branches, tags and notes with their
names, the commits of all pull requests), the current files, and with `package` the newest source package on PyPI.

[`sweep_history()`](_autosummary/pubcheck.history.html.md#pubcheck.history.sweep_history) gives one JSON-ready line per repository, and never the text it found:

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

| [`SWEEP_SECONDS`](_autosummary/pubcheck.history.html.md#pubcheck.history.SWEEP_SECONDS)     | Seconds one repository may take, its clone and its package included.               |
|--------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`ASK_SECONDS`](_autosummary/pubcheck.history.html.md#pubcheck.history.ASK_SECONDS)       | Seconds to ask GitHub about one repository, and to ask the registry for its names. |
| [`FRESH_SECONDS`](_autosummary/pubcheck.history.html.md#pubcheck.history.FRESH_SECONDS)     | the registry grows.                                                                |
| [`OWNER_CAP`](_autosummary/pubcheck.history.html.md#pubcheck.history.OWNER_CAP)         | The most repositories `gh` lists of one owner.                                     |
| [`NOT_LOCATED`](_autosummary/pubcheck.history.html.md#pubcheck.history.NOT_LOCATED)       | Where something is when time ran out before the place was known.                   |
| [`TRIAL_MERGES`](_autosummary/pubcheck.history.html.md#pubcheck.history.TRIAL_MERGES)      | served, but nobody's text.                                                         |
| [`MESSAGES`](_autosummary/pubcheck.history.html.md#pubcheck.history.MESSAGES)          | messages, and the names of the refs themselves.                                    |
| [`LONG_NAME`](_autosummary/pubcheck.history.html.md#pubcheck.history.LONG_NAME)         | A name of so many letters is looked for inside the words of a path too.            |
| [`PLAIN`](_autosummary/pubcheck.history.html.md#pubcheck.history.PLAIN)             | Letters that do not come apart into a plain one and its accent.                    |
| [`OPAQUE`](_autosummary/pubcheck.history.html.md#pubcheck.history.OPAQUE)            | more likely a key, whatever its form, than a name.                                 |
| [`PIECES`](_autosummary/pubcheck.history.html.md#pubcheck.history.PIECES)            | Pieces between underscores that are looked at together.                            |
| [`PATH_DETECTORS`](_autosummary/pubcheck.history.html.md#pubcheck.history.PATH_DETECTORS)    | the others look for sentences.                                                     |
| [`Found`](_autosummary/pubcheck.history.html.md#pubcheck.history.Found)             | `term` is the text found, and never leaves here.                                   |
| [`HISTORY_DETECTORS`](_autosummary/pubcheck.history.html.md#pubcheck.history.HISTORY_DETECTORS) | all that an attended check does, and any machine's paths.                          |

### Functions

| [`default_out`](_autosummary/pubcheck.history.html.md#pubcheck.history.default_out)()                                     | Where the lines are kept: beside the check's own log, never in a checkout.                                                                               |
|----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`exit_code`](_autosummary/pubcheck.history.html.md#pubcheck.history.exit_code)(lines)                                  | 0 nothing found, 1 something found, 2 a repository was not read whole.                                                                                   |
| [`extra_patterns`](_autosummary/pubcheck.history.html.md#pubcheck.history.extra_patterns)(text, ctx)                         | The patterns of [`pubcheck.sweep.EXTRA_PATTERNS`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.EXTRA_PATTERNS): any machine's home folder. |
| [`github_url`](_autosummary/pubcheck.history.html.md#pubcheck.history.github_url)(repo)                                  | Where `repo` is cloned from.                                                                                                                             |
| [`machine_key`](_autosummary/pubcheck.history.html.md#pubcheck.history.machine_key)()                                     | The key of this machine's ids, made at the first use.                                                                                                    |
| [`owned_repositories`](_autosummary/pubcheck.history.html.md#pubcheck.history.owned_repositories)(owner, \*[, gh])               | The public repositories of `owner`, each with whether it is a fork.                                                                                      |
| [`sweep_history`](_autosummary/pubcheck.history.html.md#pubcheck.history.sweep_history)([repos, owners, out, package, ...]) | The line of each of `repos` and of the public repositories of `owners`, as soon as it is known.                                                          |
| [`sweep_repository`](_autosummary/pubcheck.history.html.md#pubcheck.history.sweep_repository)(repo, \*[, reference, ...])      | The line of one repository (see the module), whatever its visibility; never raises for what goes wrong on the way.                                       |
| [`target`](_autosummary/pubcheck.history.html.md#pubcheck.history.target)(named)                                     | `(OWNER/REPO, its checkout or None)` of what a caller names: a repository, or the path of a checkout, written with a leading `.`, `/` or `~`.            |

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

The patterns of [`pubcheck.sweep.EXTRA_PATTERNS`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.EXTRA_PATTERNS): any machine’s home folder.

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

`out` is the file the lines are kept in ([`default_out()`](_autosummary/pubcheck.history.html.md#pubcheck.history.default_out)), made readable by its
owner only; a repository read whole less than `fresh_seconds` ago and unchanged since is
not read again. A private repository, and an owner’s fork (the history of another
project), is left out with a line that says so; a fork named in `repos` is read.
`options` go to [`sweep_repository()`](_autosummary/pubcheck.history.html.md#pubcheck.history.sweep_repository).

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


# _autosummary/pubcheck.hold.html.md

# pubcheck.hold

A held post becomes a desk item: an issue in a private repo, labelled for the desk.

Three modules, one public surface (everything here is importable from `pubcheck.hold`):

- [`render`](_autosummary/pubcheck.hold.render.html.md#module-pubcheck.hold.render): the text of a desk item (redaction, title, key, body); pure.
- [`store`](_autosummary/pubcheck.hold.store.html.md#module-pubcheck.hold.store): the local ledger of holds and the one-time approvals.
- [`desk`](_autosummary/pubcheck.hold.desk.html.md#module-pubcheck.hold.desk): filing the issue ([`file_hold()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.file_hold)), accepting and closing it.

```pycon
>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
```

### Functions

| [`approve`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.approve)(key, \*[, now])                            | Approve, once, the post held under `key`: the next send of the same text to the same target passes.                                                                                                                                                                                                |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`consume_approval`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.consume_approval)(key, \*[, now])                   | Whether `key` was approved (and not expired); the approval is used up either way.                                                                                                                                                                                                                  |
| [`file_hold`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.                                                                                                                                                                                                                |
| [`grant_approval`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.grant_approval)(key, \*[, now])                     | Record an approval for `key` (see [`pubcheck.hold.approve()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.approve)).                                                                                                                                                                                       |
| [`hold_body`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.hold_body)(verdict, \*, target, text, title[, ...]) | The desk item's body: why it was held, what would have been published, and the key.                                                                                                                                                                                                                |
| [`hold_key`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.hold_key)(verdict, target)                          | What makes two holds the same desk item: the same text to the same target.                                                                                                                                                                                                                         |
| [`hold_title`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.hold_title)(target, title)                          | `held: <target>: <title>`, short enough for a desk card.                                                                                                                                                                                                                                           |
| [`redact`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.redact)(text)                                       | `text` with every credential-shaped string replaced by its pattern's name.                                                                                                                                                                                                                         |
| [`resolve_hold`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.resolve_hold)(key, outcome, \*[, budget])           | Close out a desk item: its body is cut down to the target, the key and the `outcome` (the held text is no longer needed there); an ignored one is closed too.                                                                                                                                      |
| [`scanner_found`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.scanner_found)(verdict)                             | Whether the external secret scanner found a credential in the post, one that [`redact()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.redact) may not be able to locate.                                                                                                                                  |
| [`shown_text`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.shown_text)(verdict, text)                          | `text` as a desk item may show it: [`redact()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.redact)-ed, or `WITHHELD` whole when the external scanner found a credential ([`scanner_found()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.scanner_found)), since the redaction patterns cannot be relied on to find it. |

### pubcheck.hold.approve(key, `*`, now=None)

Approve, once, the post held under `key`: the next send of the same text to the
same target passes. False when no hold has that key.

The key ([`hold_key()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.hold_key)) binds the target and the exact text, so a reworded post
is not approved. The approval is consumed by [`consume_approval()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.consume_approval) and expires
after `APPROVAL_SECONDS`.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.consume_approval(key, `*`, now=None)

Whether `key` was approved (and not expired); the approval is used up either way.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.file_hold(verdict, `*`, target, text, title=None, more=(), config=None, budget=None, unshared=False)

File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`. Never raises.

`unshared` is for a post whose text must not reach anyone but the owner (a client’s
repository): the text is copied into the hold repo only when it has no outside
collaborators and no teams; otherwise the item names only the target, the reasons and
the key, and the text stays in the local store (`local_only` in the answer).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.hold.grant_approval(key, `*`, now=None)

Record an approval for `key` (see [`pubcheck.hold.approve()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.approve)).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.hold.hold_body(verdict, `*`, target, text, title, more=(), local_only=False, accept=False)

The desk item’s body: why it was held, what would have been published, and the key.

`local_only` leaves the text, the title and what is published with it out (the hold
repo is shared): the body names only the target, the reasons and the key.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.hold_key(verdict, target)

What makes two holds the same desk item: the same text to the same target.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.hold_title(target, title)

`held: <target>: <title>`, short enough for a desk card.

```pycon
>>> hold_title("github:o/r", "Fix the thing")
'held: github:o/r: Fix the thing'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.redact(text)

`text` with every credential-shaped string replaced by its pattern’s name.

```pycon
>>> redact("a -----BEGIN RSA PRIVATE KEY-----\nMIIE\nxyz\n-----END RSA PRIVATE KEY----- b")
'a [credential redacted: private_key_block] b'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.resolve_hold(key, outcome, `*`, budget=None)

Close out a desk item: its body is cut down to the target, the key and the
`outcome` (the held text is no longer needed there); an ignored one is closed too.

Never raises. Returns `{"resolved": bool, "reason"?}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.hold.scanner_found(verdict)

Whether the external secret scanner found a credential in the post, one that
[`redact()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.redact) may not be able to locate.

```pycon
>>> scanner_found(Verdict("flag", findings=[("credential", "betterleaks:aws")]))
True
>>> scanner_found(Verdict("flag", findings=[("credential", "github_token")]))
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.shown_text(verdict, text)

`text` as a desk item may show it: [`redact()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.redact)-ed, or `WITHHELD` whole
when the external scanner found a credential ([`scanner_found()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.scanner_found)), since the
redaction patterns cannot be relied on to find it.

```pycon
>>> shown_text(Verdict("flag"), "token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
>>> shown_text(Verdict("flag", findings=[("credential", "x:y")]), "x") == WITHHELD
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### Modules

| [`desk`](_autosummary/pubcheck.hold.desk.html.md#module-pubcheck.hold.desk)     | The desk: filing a held post as an issue in the private hold repo, and closing it out.   |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`render`](_autosummary/pubcheck.hold.render.html.md#module-pubcheck.hold.render) | What a desk item says: the redacted text, its title, the key two holds share, the body.  |
| [`store`](_autosummary/pubcheck.hold.store.html.md#module-pubcheck.hold.store)   | The local store of holds: the ledger of what was held and the one-time approvals.        |


# _autosummary/pubcheck.hold.desk.html.md

# pubcheck.hold.desk

The desk: filing a held post as an issue in the private hold repo, and closing it out.

When an unattended writer’s text is held (flagged, or the check unavailable), nothing is
lost and nothing is refused silently: [`file_hold()`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.file_hold) opens one issue in the hold repo
(setting `hold_repo`, by default the desk’s own private repo) with the label the desk
reads (`hold_label`, by default `escalate`), carrying the target, the title, the text
and the categories, so the owner can publish it as is, edit it, or drop it.

The hold repo receives the text, so it must be private: [`file_hold()`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.file_hold) asks GitHub
(never a cache) just before filing, and files nothing when it is public or unknown, or
when no `hold_repo` is configured (its reason is then [`NO_HOLD_REPO`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.NO_HOLD_REPO)). Credential-shaped strings are redacted from the copy
([`redact()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact)). The same text held twice (a retry) is filed once:
the body carries the text’s hash, and an open issue with that hash is reused.

### Module Attributes

| [`NO_HOLD_REPO`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.NO_HOLD_REPO)   | [`file_hold()`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.file_hold)'s `reason` when no `hold_repo` is configured (a hold that is kept and shown elsewhere, such as on an approvals page, needs no desk item).   |
|-----------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`UNDER_TEST_ENV`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.UNDER_TEST_ENV) | A test suite that means to file desk items (with its own `gh`) sets this to 1.                                                                                                                           |

### Functions

| [`approve`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.approve)(key, \*[, now])                            | Approve, once, the post held under `key`: the next send of the same text to the same target passes.                                                           |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`file_hold`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.                                                                           |
| [`resolve_hold`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.resolve_hold)(key, outcome, \*[, budget])           | Close out a desk item: its body is cut down to the target, the key and the `outcome` (the held text is no longer needed there); an ignored one is closed too. |
| [`trial_reason`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.trial_reason)(target)                               | Why a hold for `target` is a trial that gets no desk item; `None` for a real one.                                                                             |

### pubcheck.hold.desk.NO_HOLD_REPO *= 'no hold_repo is configured'*

[`file_hold()`](_autosummary/pubcheck.hold.desk.html.md#pubcheck.hold.desk.file_hold)’s `reason` when no `hold_repo` is configured (a hold that is
kept and shown elsewhere, such as on an approvals page, needs no desk item).

### pubcheck.hold.desk.UNDER_TEST_ENV *= 'PUBCHECK_HOLD_UNDER_TEST'*

A test suite that means to file desk items (with its own `gh`) sets this to 1.

### pubcheck.hold.desk.approve(key, `*`, now=None)

Approve, once, the post held under `key`: the next send of the same text to the
same target passes. False when no hold has that key.

The key (`hold_key()`) binds the target and the exact text, so a reworded post
is not approved. The approval is consumed by `consume_approval()` and expires
after `APPROVAL_SECONDS`.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.desk.file_hold(verdict, `*`, target, text, title=None, more=(), config=None, budget=None, unshared=False)

File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`. Never raises.

`unshared` is for a post whose text must not reach anyone but the owner (a client’s
repository): the text is copied into the hold repo only when it has no outside
collaborators and no teams; otherwise the item names only the target, the reasons and
the key, and the text stays in the local store (`local_only` in the answer).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.hold.desk.resolve_hold(key, outcome, `*`, budget=None)

Close out a desk item: its body is cut down to the target, the key and the
`outcome` (the held text is no longer needed there); an ignored one is closed too.

Never raises. Returns `{"resolved": bool, "reason"?}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.hold.desk.trial_reason(target)

Why a hold for `target` is a trial that gets no desk item; `None` for a real one.

```pycon
>>> trial_reason("github:example/app#12")
'the target is a placeholder'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/pubcheck.hold.render.html.md

# pubcheck.hold.render

What a desk item says: the redacted text, its title, the key two holds share, the body.

Pure text in, text out: nothing here reads state or asks GitHub. [`redact()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact) replaces
credential-shaped strings, and [`shown_text()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.shown_text) is a text as a desk item (or an
approvals card) may show it; [`hold_key()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_key) is what makes two holds the same desk item;
[`hold_body()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_body) is the issue body.

```pycon
>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
```

### Module Attributes

| [`MARKER`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.MARKER)     | The comment in a desk item's body that carries its [`hold_key()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_key).   |
|-------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`LOCAL_ONLY`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.LOCAL_ONLY) | What a desk item shows in place of the text when the hold repo is shared.                                         |
| [`PEM_BLOCK`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.PEM_BLOCK)  | A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).                            |
| [`WITHHELD`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.WITHHELD)   | What a desk item shows instead of a text whose credential only the scanner found.                                 |

### Functions

| [`hold_body`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_body)(verdict, \*, target, text, title[, ...])   | The desk item's body: why it was held, what would have been published, and the key.                                                                                                                                                                                                                                                               |
|-------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`hold_key`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_key)(verdict, target)                            | What makes two holds the same desk item: the same text to the same target.                                                                                                                                                                                                                                                                        |
| [`hold_title`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_title)(target, title)                            | `held: <target>: <title>`, short enough for a desk card.                                                                                                                                                                                                                                                                                          |
| [`redact`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact)(text)                                         | `text` with every credential-shaped string replaced by its pattern's name.                                                                                                                                                                                                                                                                        |
| [`scanner_found`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.scanner_found)(verdict)                               | Whether the external secret scanner found a credential in the post, one that [`redact()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact) may not be able to locate.                                                                                                                                                                                 |
| [`shown_text`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.shown_text)(verdict, text)                            | `text` as a desk item may show it: [`redact()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact)-ed, or [`WITHHELD`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.WITHHELD) whole when the external scanner found a credential ([`scanner_found()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.scanner_found)), since the redaction patterns cannot be relied on to find it. |

### pubcheck.hold.render.LOCAL_ONLY *= '[not copied: the hold repo is shared, so the text stays in the local store]'*

What a desk item shows in place of the text when the hold repo is shared.

### pubcheck.hold.render.MARKER *= 'pubcheck-hold'*

The comment in a desk item’s body that carries its [`hold_key()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.hold_key).

### pubcheck.hold.render.PEM_BLOCK *= re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY-----.\*?(?:-----END [A-Z ]\*PRIVATE KEY-----|\\\\Z)', re.DOTALL)*

A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).

### pubcheck.hold.render.WITHHELD *= '[withheld: a secret scanner found a credential here; read the post at its source]'*

What a desk item shows instead of a text whose credential only the scanner found.

### pubcheck.hold.render.hold_body(verdict, `*`, target, text, title, more=(), local_only=False, accept=False)

The desk item’s body: why it was held, what would have been published, and the key.

`local_only` leaves the text, the title and what is published with it out (the hold
repo is shared): the body names only the target, the reasons and the key.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.render.hold_key(verdict, target)

What makes two holds the same desk item: the same text to the same target.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.render.hold_title(target, title)

`held: <target>: <title>`, short enough for a desk card.

```pycon
>>> hold_title("github:o/r", "Fix the thing")
'held: github:o/r: Fix the thing'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.render.redact(text)

`text` with every credential-shaped string replaced by its pattern’s name.

```pycon
>>> redact("a -----BEGIN RSA PRIVATE KEY-----\nMIIE\nxyz\n-----END RSA PRIVATE KEY----- b")
'a [credential redacted: private_key_block] b'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### pubcheck.hold.render.scanner_found(verdict)

Whether the external secret scanner found a credential in the post, one that
[`redact()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact) may not be able to locate.

```pycon
>>> scanner_found(Verdict("flag", findings=[("credential", "betterleaks:aws")]))
True
>>> scanner_found(Verdict("flag", findings=[("credential", "github_token")]))
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.render.shown_text(verdict, text)

`text` as a desk item may show it: [`redact()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.redact)-ed, or [`WITHHELD`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.WITHHELD) whole
when the external scanner found a credential ([`scanner_found()`](_autosummary/pubcheck.hold.render.html.md#pubcheck.hold.render.scanner_found)), since the
redaction patterns cannot be relied on to find it.

```pycon
>>> shown_text(Verdict("flag"), "token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
>>> shown_text(Verdict("flag", findings=[("credential", "x:y")]), "x") == WITHHELD
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/pubcheck.hold.store.html.md

# pubcheck.hold.store

The local store of holds: the ledger of what was held and the one-time approvals.

Files in the private state folder (the log’s folder), keyed by the hold’s key. The ledger
keeps the target and the desk item’s URL (the held text is dropped once resolved); an
approval is a timestamp, used up by [`consume_approval()`](_autosummary/pubcheck.hold.store.html.md#pubcheck.hold.store.consume_approval).

### Module Attributes

| [`APPROVAL_SECONDS`](_autosummary/pubcheck.hold.store.html.md#pubcheck.hold.store.APPROVAL_SECONDS)   | How long an approval stays valid, in seconds.   |
|---------------------------------------------------------------------|-------------------------------------------------|

### Functions

| [`consume_approval`](_autosummary/pubcheck.hold.store.html.md#pubcheck.hold.store.consume_approval)(key, \*[, now])   | Whether `key` was approved (and not expired); the approval is used up either way.                                                  |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`grant_approval`](_autosummary/pubcheck.hold.store.html.md#pubcheck.hold.store.grant_approval)(key, \*[, now])     | Record an approval for `key` (see [`pubcheck.hold.approve()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.approve)). |

### pubcheck.hold.store.APPROVAL_SECONDS *= 604800*

How long an approval stays valid, in seconds.

### pubcheck.hold.store.consume_approval(key, `*`, now=None)

Whether `key` was approved (and not expired); the approval is used up either way.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.store.grant_approval(key, `*`, now=None)

Record an approval for `key` (see [`pubcheck.hold.approve()`](_autosummary/pubcheck.hold.html.md#pubcheck.hold.approve)).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/pubcheck.named.html.md

# pubcheck.named

Which repositories a text names, the surest to be one first.

A text is full of `a/b` that is no repository (a file, a package scope, “and/or”), and
asking GitHub costs time, so [`named_slugs()`](_autosummary/pubcheck.named.html.md#pubcheck.named.named_slugs) ranks what it finds and its caller asks
about the first few. It reads the forms people write: a GitHub address (web, API, ssh,
raw), a badge or notebook address that carries one, `owner/repo#12`, an API path, and a
plain `owner/repo`, alone or at the start of a longer path. What may be a secret is
left out, since asking about it sends it away: the user name and password of an address,
and, but for what surely is a repository (a GitHub address, an API path, an issue number),
what is written as a password (`password: a/b`, a plain repository there too) and what
reads like random characters (a key, a checksum). These are rules of thumb: they miss a
password with a comma in it, a short piece of a key, on the web a password that reads
like a port, a path and a query (`http://ada:1234/x?y=s@db`), and one after an ssh
host with no `@` behind it (`ssh://git@db:s3/cr`), and drop a name that looks like
one, or that a short code follows (`owner/repo/v2/B3/2026Q1/x9`).

```pycon
>>> named_slugs(["see src/main.py, clientco/merger and acme/vault#12. 3/4"])
['acme/vault', 'clientco/merger', 'src/main.py']
>>> named_slugs(["https://github.com/acme/vault.git, x/y/z and me/notes."], owners=["Me"])
['acme/vault', 'me/notes', 'x/y']
```

### Functions

| [`named_slugs`](_autosummary/pubcheck.named.html.md#pubcheck.named.named_slugs)(texts, \*[, owners])   | The `owner/repo` slugs `texts` name, each once, the surest to be a repository first: in a GitHub address or with an issue number; then by one of `owners` (those already known to have repositories); then a plain `owner/repo`; then the first two parts of a longer path; then two plain words; last what reads like a file, a directory or a package scope.   |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|

### pubcheck.named.named_slugs(texts, `*`, owners=())

The `owner/repo` slugs `texts` name, each once, the surest to be a repository
first: in a GitHub address or with an issue number; then by one of `owners` (those
already known to have repositories); then a plain `owner/repo`; then the first two
parts of a longer path; then two plain words; last what reads like a file, a directory
or a package scope.

```pycon
>>> named_slugs(["@babel/core@7.1 a.b/c src/a.py#L1 gh api /repos/acme/vault/pulls"])
['acme/vault', 'babel/core', 'src/a.py']
```

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]


# _autosummary/pubcheck.push.html.md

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
no attribute, quoting or encoding hides a line. It looks for [`PUSH_DETECTORS`](_autosummary/pubcheck.push.html.md#pubcheck.push.PUSH_DETECTORS): names from
the registry, a description of a person, a credential.

The exit code is [`FOUND`](_autosummary/pubcheck.push.html.md#pubcheck.push.FOUND) on a finding and only then, so that a hook can tell it from a
command that is missing, old or broken. Whatever could not be checked is said and does not
stop the push: a hook that runs on every push must never be the reason an ordinary one fails.
A finding made before something went wrong still counts.

```pycon
>>> pieces("abcdefgh", size=5, overlap=2)
['abcde', 'defgh']
```

### Module Attributes

| [`PUSH_DETECTORS`](_autosummary/pubcheck.push.html.md#pubcheck.push.PUSH_DETECTORS)   | What stops a push.                                                                         |
|-------------------------------------------------------------------|--------------------------------------------------------------------------------------------|
| [`FOUND`](_autosummary/pubcheck.push.html.md#pubcheck.push.FOUND)            | no shell, shim or Python error uses it.                                                    |
| [`OVERRIDE_ENV`](_autosummary/pubcheck.push.html.md#pubcheck.push.OVERRIDE_ENV)     | Set to any value for one push, to publish despite the findings.                            |
| [`PUSH_SECONDS`](_autosummary/pubcheck.push.html.md#pubcheck.push.PUSH_SECONDS)     | Seconds the whole check may take, and of those, each question to GitHub.                   |
| [`PUSH_CHARS`](_autosummary/pubcheck.push.html.md#pubcheck.push.PUSH_CHARS)       | The most characters read of a whole push.                                                  |
| [`BATCH_CHARS`](_autosummary/pubcheck.push.html.md#pubcheck.push.BATCH_CHARS)      | a check per text would make a large push slow.                                             |
| [`GIT`](_autosummary/pubcheck.push.html.md#pubcheck.push.GIT)              | git, reading each object as it was published, whatever a `refs/replace` puts in its place. |

### Functions

| [`as_text`](_autosummary/pubcheck.push.html.md#pubcheck.push.as_text)(content)                                   | A file's content as text, whatever git calls it; `None` for a picture, an archive.                                                                        |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`check_push`](_autosummary/pubcheck.push.html.md#pubcheck.push.check_push)(refs, \*, remote, url[, repo_dir, ...]) | Check what a push of `refs` to `url` publishes.                                                                                                           |
| [`github_repo`](_autosummary/pubcheck.push.html.md#pubcheck.push.github_repo)(url, \*[, ssh_hostname, note])         | `owner/repo` when `url` pushes to GitHub, by any of its addresses or an ssh alias; `gist.github.com/ID` for a gist.                                       |
| [`judged`](_autosummary/pubcheck.push.html.md#pubcheck.push.judged)(texts, ask, \*, end)                        | `(place, found)` for each of `texts`, `(place, text)`, where `ask` finds something.                                                                       |
| [`main`](_autosummary/pubcheck.push.html.md#pubcheck.push.main)(remote, url, \*[, refs, out])                 | The hook: [`FOUND`](_autosummary/pubcheck.push.html.md#pubcheck.push.FOUND) on a finding, else 0.                                                                    |
| [`own_names`](_autosummary/pubcheck.push.html.md#pubcheck.push.own_names)(repo, \*, git)                           | The writer's own names, no news to anybody: the repository's owner, git's `user.name`.                                                                    |
| [`pieces`](_autosummary/pubcheck.push.html.md#pubcheck.push.pieces)(text, \*[, size, overlap])                  | `text` in pieces of `size` characters that overlap, so nothing is cut in two unseen.                                                                      |
| [`published_texts`](_autosummary/pubcheck.push.html.md#pubcheck.push.published_texts)(tips, known, \*, git[, note, ...]) | `(place, text)` for all that `tips` add to the `known` commits: messages, and for each file a commit touches, its name and the lines it had in no parent. |
| [`pushed_tips`](_autosummary/pubcheck.push.html.md#pubcheck.push.pushed_tips)(refs)                                  | `(pushed, already there)` object names of git's `pre-push` lines.                                                                                         |
| [`tree_texts`](_autosummary/pubcheck.push.html.md#pubcheck.push.tree_texts)(tree, place, \*, git, read, gap)        | `(place and path, text)` of each file of `tree`; `gap` is told what is not there.                                                                         |

### Classes

| [`Git`](_autosummary/pubcheck.push.html.md#pubcheck.push.Git)(repo_dir, end, \*[, seconds, alone])         | git in one checkout, until a moment: then what runs is stopped, `TimeoutError`.         |
|---------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| [`PushReport`](_autosummary/pubcheck.push.html.md#pubcheck.push.PushReport)([findings, unread, confirmed_public]) | What a push check found: `findings` as `(place, categories)`, and what it did not read. |

### pubcheck.push.BATCH_CHARS *= 400000*

a check per text would make a large push slow.

* **Type:**
  Characters given to one check

### pubcheck.push.FOUND *= 10*

no shell, shim or Python error uses it.

* **Type:**
  The exit code of a finding

### pubcheck.push.GIT *= ('git', '--no-replace-objects')*

git, reading each object as it was published, whatever a `refs/replace` puts in its place.

### *class* pubcheck.push.Git(repo_dir, end, `*`, seconds=30.0, alone=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

git in one checkout, until a moment: then what runs is stopped, `TimeoutError`.

`alone`: in `repo_dir` whatever repository the environment names, as it does in a
hook or an alias of git’s.

#### objects()

A function that gives `(type, content)` of an object, from one running git.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`Callable`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Callable)]

#### text(\*args, \*\*kwargs)

What git prints, as text; empty when it fails.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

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

### pubcheck.push.as_text(content)

A file’s content as text, whatever git calls it; `None` for a picture, an archive.

```pycon
>>> as_text(b"a\0b token"), as_text("a".encode("utf-16")), as_text(bytes(range(32)) * 9)
('a\x00b token', 'a', None)
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)

### pubcheck.push.check_push(refs, \*, remote, url, repo_dir=None, seconds=30.0, max_chars=40000000, detectors=(<function registry>, <function person_profile>, <function credential>), check=None, visibility=None)

Check what a push of `refs` to `url` publishes. `visibility`: known answers.

Never raises for what goes wrong on the way: it is noted, beside the findings so far.

* **Return type:**
  [`PushReport`](_autosummary/pubcheck.push.html.md#pubcheck.push.PushReport)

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

### pubcheck.push.judged(texts, ask, `*`, end)

`(place, found)` for each of `texts`, `(place, text)`, where `ask` finds something.

`ask` is asked once for a batch of texts, then text by text to say where, until the
moment `end`: then a batch known to hold something comes back once, its place `None`,
and `TimeoutError` is raised. When reading `texts` fails, what was read is judged first.

```pycon
>>> said = judged([("a", "x"), ("b", "BAD")], lambda ts: {t for t in ts if t == "BAD"},
...     end=time.monotonic() + 9)
>>> list(said)
[('b', {'BAD'})]
```

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None), [`set`](https://docs.python.org/3/builtins/stdtypes.html#set)]]

### pubcheck.push.main(remote, url, `*`, refs=None, out=None, \*\*kwargs)

The hook: [`FOUND`](_autosummary/pubcheck.push.html.md#pubcheck.push.FOUND) on a finding, else 0. Says why on `out` (stderr).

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

### pubcheck.push.published_texts(tips, known, \*, git, note=<function <lambda>>, gap=None, renames=True)

`(place, text)` for all that `tips` add to the `known` commits: messages, and for
each file a commit touches, its name and the lines it had in no parent. With `renames`
a file that only moved adds nothing; without, all its lines are added at the new place.
`gap` is told of what should have been read and was not (default: `note`).

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.push.pushed_tips(refs)

`(pushed, already there)` object names of git’s `pre-push` lines.

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### pubcheck.push.tree_texts(tree, place, `*`, git, read, gap)

`(place and path, text)` of each file of `tree`; `gap` is told what is not there.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]


# _autosummary/pubcheck.rewrite.html.md

# pubcheck.rewrite

Reword already-published texts a sweep flagged: plan by explicit rules, apply only when told.

The sweep ([`pubcheck.sweep`](_autosummary/pubcheck.sweep.html.md#module-pubcheck.sweep)) finds texts that would be flagged now. This module is its
second step, built to be hard to misuse:

* **Rules, not judgment.** Only a text whose categories are all covered by a rule is planned.
  The default rules ([`RULES`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.RULES)) rewrite another person’s or machine’s home path to a
  neutral form (`$PP/...` for a projects folder, `~` for a home). A credential, an owner
  relation or anything else is reported as `skipped` with the reason: a real credential is
  a rotation, never an edit, and prose needs a human.
* **Dry run first.** [`plan_fixes()`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.plan_fixes) only computes `{old, new, diff}`. Nothing is
  written to GitHub unless [`apply_fixes()`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.apply_fixes) is called, and the CLI needs `--apply`.
* **Never overwrite what changed.** Before editing, [`apply_fix()`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.apply_fix) re-reads the live text
  and refuses unless its hash is the one the sweep scanned; the new text must also be clean
  under the same rules, or the edit is not made.
* **Commit messages cannot be edited**, so they are skipped.

Caveat to state to users: GitHub keeps the edit history of an issue or comment, so a rewrite
hides a path from the page, it does not erase it. Removing it for good means deleting the
text, which this module never does.

### Module Attributes

| [`RULES`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.RULES)   | Ordered `(pattern, replacement)` pairs, per category.   |
|----------------------------------------------------------|---------------------------------------------------------|

### Functions

| [`apply_fix`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.apply_fix)(fix, \*[, gh, rules])      | Edit one text on GitHub; returns `'edited'` or `'skipped: <why>'`.                             |
|---------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| [`apply_fixes`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.apply_fixes)(fixes, \*[, gh])         | Apply each plan; yields `(fix, outcome)`.                                                      |
| [`plan_fixes`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.plan_fixes)(units, hits, \*[, rules]) | One plan per hit: `status` is `fix` (with `new_text` and `diff`) or `skipped` (with `reason`). |
| [`rewrite_text`](_autosummary/pubcheck.rewrite.html.md#pubcheck.rewrite.rewrite_text)(text[, rules])          | Apply every rule, in order.                                                                    |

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


# _autosummary/pubcheck.sdist.html.md

# pubcheck.sdist

The newest source package of a project on PyPI, read in memory: each file’s path and content.

A source package often ships files that nobody thinks of as published (notes, test data, a
local configuration), so [`pubcheck.history`](_autosummary/pubcheck.history.html.md#module-pubcheck.history) reads it beside the repository. Nothing is
installed, unpacked on disk or run. Both addresses are asked through `fetch`, a function
`(url) -> bytes`.

### Module Attributes

| [`PROJECT_NAME`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.PROJECT_NAME)   | What PyPI accepts as a name.                                  |
|-----------------------------------------------------------------|---------------------------------------------------------------|
| [`MAX_BYTES`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.MAX_BYTES)      | The most bytes read of a package, and of one file in it.      |
| [`STALL_SECONDS`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.STALL_SECONDS)  | Seconds without an answer after which a download is given up. |

### Functions

| [`fetch`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.fetch)(url, \*, end)                    | What `url` holds; `TimeoutError` when it is not all there by the moment `end`.                                                                     |
|-----------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| [`newest_source_package`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.newest_source_package)(name, \*, fetch) | `(version, address)` of the newest release's source package, the address `None` when that release has none; `None` when PyPI does not know `name`. |
| [`packaged_files`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.packaged_files)(content)                | `(path, content)` of each file of a source package, without its top folder.                                                                        |
| [`project_name`](_autosummary/pubcheck.sdist.html.md#pubcheck.sdist.project_name)(files)                    | The name a repository gives its package; `files` reads one of its files, `""` if absent.                                                           |

### pubcheck.sdist.MAX_BYTES *= 200000000*

The most bytes read of a package, and of one file in it.

### pubcheck.sdist.PROJECT_NAME *= re.compile('[A-Z0-9]([A-Z0-9._-]\*[A-Z0-9])?', re.IGNORECASE|re.ASCII)*

What PyPI accepts as a name.

### pubcheck.sdist.STALL_SECONDS *= 20.0*

Seconds without an answer after which a download is given up.

### pubcheck.sdist.fetch(url, `*`, end)

What `url` holds; `TimeoutError` when it is not all there by the moment `end`.

* **Return type:**
  [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)

### pubcheck.sdist.newest_source_package(name, `*`, fetch)

`(version, address)` of the newest release’s source package, the address `None` when
that release has none; `None` when PyPI does not know `name`.

### pubcheck.sdist.packaged_files(content)

`(path, content)` of each file of a source package, without its top folder.

* **Return type:**
  [`Iterator`](https://docs.python.org/3/library/collections.abc.html#collections.abc.Iterator)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`bytes`](https://docs.python.org/3/builtins/stdtypes.html#bytes)]]

### pubcheck.sdist.project_name(files)

The name a repository gives its package; `files` reads one of its files, `""` if absent.

```pycon
>>> project_name({"pyproject.toml": "[project]\nname = 'octo-app'"}.get)
'octo-app'
>>> project_name({"setup.cfg": "[metadata]\nname = octo"}.get)
'octo'
>>> project_name({}.get) is None
True
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str) | [`None`](https://docs.python.org/3/builtins/constants.html#None)


# _autosummary/pubcheck.sources.html.md

# pubcheck.sources

What the check looks up: a repo’s visibility, the acquaint registry, private companions.

**Visibility** comes from a visibility cache shared with other tools on the machine
(`~/.cache/priv/repo_visibility/<sanitized remote>.json`, `$PRIV_VISIBILITY_CACHE_DIR`,
24 h; one JSON file per remote: `remote`, `slug`, `is_private`, `checked_at`). Every
fresh entry is read, whatever its remote spelling. A miss asks `gh repo view` and records
the answer in the same format. Unknown (offline, no `gh`, no such repo) is `None`,
which the check treats as public. An unattended check also asks about the repositories
its text names and the cache does not know ([`look_up_named()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.look_up_named)), so that one nobody
worked in on this machine is not published by its name.

**Readership** ([`repo_readership()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.repo_readership)) is one fresh GraphQL call, never cached: a
repository’s visibility, whether an organisation owns it, and how many outside
collaborators it has. correspond’s `before_send` asks it before treating a target as a
house target; any doubt is `None`, and the target is then checked as shared.

**The registry** is acquaint’s Do-not-identify vocabulary for a public audience
(`acquaint disclosure --audience '{"scope": "public"}' --json`), cached an hour in
`~/.cache/public-text-guard/` (`term` and `entity` only, mode 0600). A stale cache
serves when acquaint cannot be asked. `$PUBLIC_TEXT_GUARD_VOCAB_FILE` names a JSON list
to use instead, whatever the audience (tests).

For a shared target the same question is asked about its own readers
([`audience_vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)), fresh each time.

```pycon
>>> parse_slug("git@github.com:octo/app.git")
'octo/app'
>>> terms_for([{"term": "Ada Quill", "entity": "person:a"}, {"term": "AQ", "entity": "person:a"}], "o/r")
['Ada Quill']
```

### Module Attributes

| [`NAMED_LOOKUPS`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.NAMED_LOOKUPS)        | The most lookups one check makes for the repositories its text names, and their seconds.                                            |
|-----------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| [`NAMED_ROUNDS`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.NAMED_ROUNDS)         | How many times its limit a lookup may ask in all, when what it finds is public.                                                     |
| [`READERSHIP_QUERY`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.READERSHIP_QUERY)     | the name GitHub answers for (a transferred or renamed repository is followed to its new name), visibility, organisation, outsiders. |
| [`READERSHIP_TRIES`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.READERSHIP_TRIES)     | Tries of the readership lookup (a second only when the first returned no JSON).                                                     |
| [`READERSHIP_PAUSE`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.READERSHIP_PAUSE)     | Seconds between two tries of the readership lookup.                                                                                 |
| [`MAX_READERSHIP_PAUSE`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.MAX_READERSHIP_PAUSE) | a write is waiting.                                                                                                                 |

### Functions

| [`audience_vocabulary`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)(audience, \*, budget[, named])   | `(rows, available)`: the names that at least one of `audience`'s readers may not see.                                                                                                                          |
|-------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`cache_key`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.cache_key)(remote_url)                                | The cache's file name for a remote.                                                                                                                                                                            |
| [`cached_visibility`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.cached_visibility)(\*[, now, directory])              | `{slug (lowercase): is_private}` from every fresh entry of the shared visibility cache; a damaged file is passed over.                                                                                         |
| [`companion_exists`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.companion_exists)(slug, cache, \*, budget)            | Whether `slug` exists (remembered a day); `None` when it cannot be asked.                                                                                                                                      |
| [`gh_repo_view`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.gh_repo_view)(slug, \*, budget)                       | `True` private, `False` public, `"missing"` no such repo, `None` unknown.                                                                                                                                      |
| [`look_up_named`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.look_up_named)(texts, cache, \*, budget[, ...])       | `(private, unanswered)`: the private repositories `texts` name that `cache` does not know, and how many could not be asked about.                                                                              |
| [`lookup_visibility`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.lookup_visibility)(slug, cache, \*, budget[, ...])    | `True` private, `False` public, `None` unknown (does not exist, or offline).                                                                                                                                   |
| [`origin`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.origin)(directory, \*, budget)                        | `(slug, remote url)` of `directory`'s `origin`, or `(None, None)`.                                                                                                                                             |
| [`own_logins`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.own_logins)(audience)                                 | The operator's GitHub logins among the readers of `audience`.                                                                                                                                                  |
| [`own_repositories`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.own_repositories)(audience, cache, target)            | The repositories of the operator ([`own_logins()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.own_logins)) that are known to exist: the `target`, those of the visibility `cache`, and the public ones looked up lately. |
| [`parse_slug`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.parse_slug)(remote_url)                               | `owner/repo` from a github.com remote URL, else `None`.                                                                                                                                                        |
| [`repo_readership`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.repo_readership)(slug, \*, budget[, tries, pause])    | Who may read `slug`, fresh from GitHub: `{name_with_owner, visibility, in_organization, outside_collaborators}`.                                                                                               |
| [`terms_for`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.terms_for)(vocab, repo)                               | The terms to scan for when posting to `repo`.                                                                                                                                                                  |
| [`vocabulary`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.vocabulary)(\*, budget)                               | `(rows, available)`: acquaint's public-audience vocabulary `[{term, entity}]`, cached `VOCAB_TTL`.                                                                                                             |
| [`without_own_organisations`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.without_own_organisations)(rows, audience, \*, ...)   | `rows` (of [`audience_vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)) without the names of the operator's own organisations: those whose GitHub `logins` they declared (`own_organisations`).     |
| [`write_visibility`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.write_visibility)(slug, is_private[, remote])         | Record a verdict in the shared cache's format.                                                                                                                                                                 |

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

`audience` is the record [`pubcheck.correspond.disclosure_audience()`](_autosummary/pubcheck.correspond.html.md#pubcheck.correspond.disclosure_audience) makes of a
correspond `Audience`, which acquaint judges: each listed reader by their own
clearance, the readers it cannot list as strangers or at their organisation’s recorded
clearance. Any other mapping (one that does not say `readers_know_each_other`, such
as an `Audience` as correspond writes it) has not been checked for readers nobody
could list, so it is judged as read by strangers too. `None` means the readers are
unknown: every name a public reader may not see is withheld ([`vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.vocabulary)).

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

At most `limit` are looked up ([`named_slugs()`](_autosummary/pubcheck.named.html.md#pubcheck.named.named_slugs)’ first), not
counting those that prove public (a list of requirements would take every place), nor
more than [`NAMED_ROUNDS`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.NAMED_ROUNDS) times that in all; [`NAMED_LOOKUPS`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.NAMED_LOOKUPS) at a time, within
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

The repositories of the operator ([`own_logins()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.own_logins)) that are known to exist: the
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

`rows` (of [`audience_vocabulary()`](_autosummary/pubcheck.sources.html.md#pubcheck.sources.audience_vocabulary)) without the names of the operator’s own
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


# _autosummary/pubcheck.sweep.html.md

# pubcheck.sweep

Audit what was already published: gather an account’s public texts, scan them with pubcheck.

`pubcheck.check` judges one text before it is posted. A sweep answers the other question:
*which of the texts already posted would be flagged now?* Two steps, each resumable:

1. [`gather()`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.gather) finds every issue and PR the account created or updated in a window
   (`gh search`, split by day because search caps at 1000 results, throttled), fetches
   each one’s title, body, comments, reviews, review comments and PR commit messages in one
   GraphQL query, and keeps the author’s own texts created inside the window in repos that
   are public. Every response is cached, so a run stopped by a rate limit resumes.
2. [`scan()`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.scan) runs each unit through [`pubcheck.check()`](_autosummary/pubcheck.html.md#pubcheck.check) and records, per flagged unit,
   only categories, the rule names behind them, the URL and a hash of the text, never the
   text or a matched term.

A unit is `{repo, kind, number, url, ref, created, text}`; `ref` is what a later edit
needs (the issue or PR number for a body, the node id for a comment, the sha for a commit).
Rewriting texts in place is deliberately not part of this module: it needs explicit rules
and a diff review, and a real credential is a rotation, never an edit.

The two gaps a sweep exposes in the single-text check are handled here, by seam: *other
machines’ paths* ([`EXTRA_PATTERNS`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.EXTRA_PATTERNS), passed as `extra_patterns`) and *credential
false positives* on commit SHAs and prose such as `pass: tests` ([`mask_noise()`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.mask_noise)).

### Module Attributes

| [`GhRunner`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.GhRunner)       | a callable `(args) -> parsed JSON or None`.                                    |
|-----------------------------------------------------------------|--------------------------------------------------------------------------------|
| [`EXTRA_PATTERNS`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.EXTRA_PATTERNS) | Patterns a text can carry from another machine of the same fleet, by category. |

### Functions

| [`fetch_item`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.fetch_item)(repo, number, \*, cache[, gh])       | One issue or PR with its comments, reviews and commits, from the cache or GraphQL.                |
|--------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------|
| [`find_targets`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.find_targets)(owners, since, until, \*, cache)   | `{(repo, number): 'prs'|'issues'}` created or updated in `[since, until)`, day by day.            |
| [`gather`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.gather)(owners, since, until, \*, cache[, ...])  | Yield the units of every public item the owners' accounts touched in `[since, until)`.            |
| [`gh_json`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.gh_json)(args)                                   | Run `gh` and parse its JSON output; `None` on any failure (the caller retries).                   |
| [`mask_noise`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.mask_noise)(text, \*[, is_word])                 | Hide what the generic credential shape mistakes for a secret, for the scan only.                  |
| [`public_repos`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.public_repos)(repos, \*, cache[, gh])            | The repos GitHub says are public; the answers are cached, an unknown one is left out.             |
| [`scan`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.scan)(units, \*[, check, extra_patterns, ...])   | Yield one hit per flagged unit: categories, rule names, URL and a hash, never the text.           |
| [`sweep`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.sweep)(owners, since, until, out_dir, \*[, ...]) | Gather then scan; writes `units.jsonl` and `hits.jsonl` in `out_dir`; returns counts by category. |
| [`units_of`](_autosummary/pubcheck.sweep.html.md#pubcheck.sweep.units_of)(repo, number, node, \*, since, ...)    | The author's texts of one item created in `[since, until)` (commit messages: any author).         |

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


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-26 11:16 UTC** from commit 748fd6c on branch main, for **pubcheck 0.0.29** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 748fd6c53361feab47b6a76d852c9a5b14fa4df3 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/pubcheck   |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/pubcheck                                                           |
| Run          | 51939683386                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 748fd6c53361feab47b6a76d852c9a5b14fa4df3 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                             |
|---------------|-----------------------------|
| theme         | auto (Sphinx theme shibuya) |
| accent        | #87356b                     |
| api_generator | autosummary                 |
| ignore        | tests/, scrap/, examples/   |
| agent_outputs | true                        |
| aggregates    | md                          |
| ai_artifacts  | true                        |

## Package on PyPI

Latest release: 0.0.29, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/pubcheck && cd pubcheck
git checkout 748fd6c53361feab47b6a76d852c9a5b14fa4df3
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


