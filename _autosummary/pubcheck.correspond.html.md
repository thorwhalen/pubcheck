# pubcheck.correspond

correspond’s `before_send` check: the publication check for every write correspond makes.

Set it once at the top of correspond’s config file (`~/.config/correspond/config.toml`):

```default
before_send = "pubcheck.correspond:before_send"
```

For a write whose audience is **public** (correspond resolves an unknown audience to
public), it runs [`pubcheck.check()`](pubcheck.html.md#pubcheck.check) on the draft’s title and text, unattended: a
correspond write has nobody reading it before it goes out, so @mentions are held and an
unavailable check holds too (fail closed). Assignees and the `notify` list notify people,
so they hold as mentions; labels, a milestone, a discussion category and attachment names
are checked with the text.

A **shared** audience (a group, an organisation, or named readers that include someone
other than the operator, such as a private repository with outside collaborators) is
checked the same way with the shared detectors (`check(..., shared=True)`): credentials,
session links, the operator’s other private work and paths, and @mentions. Only an
audience of the operator alone (their own devices, a private repository nobody else
reads) passes unchanged.

A held write raises `correspond.errors.NeedsApproval` with the categories (never the
text) in its details. On a real send, not a dry run, the held post also becomes a desk
item ([`pubcheck.hold.file_hold()`](pubcheck.hold.html.md#pubcheck.hold.file_hold)), whose URL is in the details as `desk_item`.
[`make_before_send()`](#pubcheck.correspond.make_before_send) builds a check with other settings or another `hold`.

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

| [`UNLISTED`](#pubcheck.correspond.UNLISTED)                                     | correspond's reader class for a GitHub repository whose collaborators it could not list (its own constant when correspond is importable, this copy otherwise).   |
|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`before_send`](#pubcheck.correspond.before_send)(ref, draft, audience, \*[, ...]) | The check correspond's config names: `before_send = "pubcheck.correspond:before_send"`.                                                                          |

### Functions

| [`before_send`](#pubcheck.correspond.before_send)(ref, draft, audience, \*[, ...])   | The check correspond's config names: `before_send = "pubcheck.correspond:before_send"`.   |
|-------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|
| [`make_before_send`](#pubcheck.correspond.make_before_send)(\*[, config, hold, check])    | A correspond `before_send` check; `config` overrides pubcheck's settings (`hold_repo`…).  |
| [`review_target`](#pubcheck.correspond.review_target)(target, patterns)                | The first of `patterns` that `target` (a correspond reference) matches, or `""`.          |

### pubcheck.correspond.UNLISTED *= 'collaborators and team members the gh account cannot list'*

correspond’s reader class for a GitHub repository whose collaborators it could not
list (its own constant when correspond is importable, this copy otherwise).

### pubcheck.correspond.before_send(ref, draft, audience, , operation='send', dry_run=False, message_id=None, \*\*context)

The check correspond’s config names: `before_send = "pubcheck.correspond:before_send"`.

### pubcheck.correspond.make_before_send(\*, config=None, hold=<function file_hold>, check=<function check>)

A correspond `before_send` check; `config` overrides pubcheck’s settings (`hold_repo`…).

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
