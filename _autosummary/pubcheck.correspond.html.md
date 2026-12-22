# pubcheck.correspond

correspond’s `before_send` check: the publication check for every write correspond makes.

Set it once at the top of correspond’s config file (`~/.config/correspond/config.toml`):

```default
before_send = "pubcheck.correspond:before_send"
```

(or `"pubcheck.correspond:before_send_no_desk"`, the same check without a desk item.)

For a write whose audience is **public** (correspond resolves an unknown audience to
public), it runs [`pubcheck.check()`](pubcheck.html.md#pubcheck.check) on the draft’s title and text, unattended: a
correspond write has nobody reading it before it goes out, so @mentions are held and an
unavailable check holds too (fail closed). Assignees and the `notify` list notify people,
so they hold as mentions; labels, a milestone, a discussion category and attachment names
are checked with the text.

A **shared** audience (a group, an organisation, or named readers that include someone
other than the operator, such as a private repository with outside collaborators) is
checked the same way with the shared detectors (`check(..., shared=True)`): credentials,
session links, the operator’s other private work and paths, @mentions, and names of people
and organisations that one of its readers may not see ([`disclosure_audience()`](#pubcheck.correspond.disclosure_audience): the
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
4. a fresh GitHub answer ([`pubcheck.sources.repo_readership()`](pubcheck.sources.html.md#pubcheck.sources.repo_readership), one GraphQL call with
   its own `HOUSE_LOOKUP_SECONDS`, tried twice only when no JSON came back) is for the
   repository asked about (not one it was transferred or renamed to), and says it is
   private (not internal), owned by an organisation, with no outside collaborator.

It fails closed: any condition that does not hold or cannot be known (no `gh`, a failed
or slow call, an account that may not count collaborators, an error in the lookup) leaves
the write checked as shared, with the check’s full budget. A dry run makes this one read,
as it makes the audience lookup, so that its plan predicts the real verdict.

A held write raises `correspond.errors.NeedsApproval` with the categories (never the
text) in its details. On a real send, not a dry run, the held post also becomes a desk
item ([`pubcheck.hold.file_hold()`](pubcheck.hold.html.md#pubcheck.hold.file_hold)), whose URL is in the details as `desk_item`
(left out when no `hold_repo` is configured, since then there is no desk item to point at).
[`make_before_send()`](#pubcheck.correspond.make_before_send) builds a check with other settings or another `hold`.

**Approval pages.** The caller may keep a held write and show it for the owner’s
approval, as a card with its text. When that text must not be shown as is (a credential
was found), this check sets `card_text` on the raised `NeedsApproval`: the text as a
desk item would show it ([`pubcheck.hold.shown_text()`](pubcheck.hold.html.md#pubcheck.hold.shown_text)). It is an attribute of the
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

| [`UNLISTED`](#pubcheck.correspond.UNLISTED)                                      | correspond's reader class for a GitHub repository whose collaborators it could not list (its own constant when correspond is importable, this copy otherwise).   |
|------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`UNLISTED_INVITES`](#pubcheck.correspond.UNLISTED_INVITES)                              | The same for invitations it could not list (an invited person reads once they accept).                                                                           |
| [`INTERNAL`](#pubcheck.correspond.INTERNAL)                                      | In the reader class of a GitHub repository every organisation of an enterprise reads.                                                                            |
| [`LIST`](#pubcheck.correspond.LIST)                                          | correspond's `widening` flag of an email to what may be a mailing list.                                                                                          |
| [`PENDING`](#pubcheck.correspond.PENDING)                                       | correspond's `authority` of a reader who was invited and has not accepted yet.                                                                                   |
| [`HOUSE_LOOKUP_SECONDS`](#pubcheck.correspond.HOUSE_LOOKUP_SECONDS)                          | Seconds the house readership lookup may take (at most the configured budget); the check that follows keeps its own full budget, whatever the lookup did.         |
| [`CREDENTIAL`](#pubcheck.correspond.CREDENTIAL)                                    | The category of a credential finding, the built-in patterns' or the external scanner's.                                                                          |
| [`before_send`](#pubcheck.correspond.before_send)(ref, draft, audience, \*[, ...])  | The check correspond's config names: `before_send = "pubcheck.correspond:before_send"`.                                                                          |
| [`before_send_no_desk`](#pubcheck.correspond.before_send_no_desk)(ref, draft, audience, \*) | The same check for a caller that shows held writes itself (an approvals page): `before_send = "pubcheck.correspond:before_send_no_desk"`.                        |

### Functions

| [`before_send`](#pubcheck.correspond.before_send)(ref, draft, audience, \*[, ...])     | The check correspond's config names: `before_send = "pubcheck.correspond:before_send"`.                                                                                                                                                                                                                                         |
|---------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`before_send_no_desk`](#pubcheck.correspond.before_send_no_desk)(ref, draft, audience, \*)    | The same check for a caller that shows held writes itself (an approvals page): `before_send = "pubcheck.correspond:before_send_no_desk"`.                                                                                                                                                                                       |
| [`card_text`](#pubcheck.correspond.card_text)(verdict, text[, title])                | What an approvals card may show in place of a held draft's text, or `None` when the text may be shown as is (no credential was found).                                                                                                                                                                                          |
| [`disclosure_audience`](#pubcheck.correspond.disclosure_audience)(target, audience, \*[, ...]) | `audience` as the record [`pubcheck.check()`](pubcheck.html.md#pubcheck.check) takes, so that a reader nobody could list, or may not know, is never assumed cleared.                                                                                                                                 |
| [`is_house_readership`](#pubcheck.correspond.is_house_readership)(facts, slug)                 | Whether a [`pubcheck.sources.repo_readership()`](pubcheck.sources.html.md#pubcheck.sources.repo_readership) answer for `slug` makes a house target: about `slug` itself (GitHub follows a transfer or a rename to another owner), private (not internal), owned by an organisation, no outside collaborator. |
| [`make_before_send`](#pubcheck.correspond.make_before_send)(\*[, config, hold, check, ...]) | A correspond `before_send` check; `config` overrides pubcheck's settings (`hold_repo`…).                                                                                                                                                                                                                                        |
| [`review_target`](#pubcheck.correspond.review_target)(target, patterns)                  | The first of `patterns` that `target` (a correspond reference) matches, or `""`.                                                                                                                                                                                                                                                |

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
([`pubcheck.hold.shown_text()`](pubcheck.hold.html.md#pubcheck.hold.shown_text): redacted, or withheld whole when the external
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

`audience` as the record [`pubcheck.check()`](pubcheck.html.md#pubcheck.check) takes, so that a reader nobody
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

Whether a [`pubcheck.sources.repo_readership()`](pubcheck.sources.html.md#pubcheck.sources.repo_readership) answer for `slug` makes a house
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
