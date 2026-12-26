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
