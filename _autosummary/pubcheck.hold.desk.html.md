# pubcheck.hold.desk

The desk: filing a held post as an issue in the private hold repo, and closing it out.

When an unattended writer’s text is held (flagged, or the check unavailable), nothing is
lost and nothing is refused silently: [`file_hold()`](#pubcheck.hold.desk.file_hold) opens one issue in the hold repo
(setting `hold_repo`, by default the desk’s own private repo) with the label the desk
reads (`hold_label`, by default `escalate`), carrying the target, the title, the text
and the categories, so the owner can publish it as is, edit it, or drop it.

The hold repo receives the text, so it must be private: [`file_hold()`](#pubcheck.hold.desk.file_hold) asks GitHub
(never a cache) just before filing, and files nothing when it is public or unknown, or
when no `hold_repo` is configured (its reason is then [`NO_HOLD_REPO`](#pubcheck.hold.desk.NO_HOLD_REPO)). Credential-shaped strings are redacted from the copy
([`redact()`](pubcheck.hold.render.html.md#pubcheck.hold.render.redact)). The same text held twice (a retry) is filed once:
the body carries the text’s hash, and an open issue with that hash is reused.

### Module Attributes

| [`NO_HOLD_REPO`](#pubcheck.hold.desk.NO_HOLD_REPO)   | [`file_hold()`](#pubcheck.hold.desk.file_hold)'s `reason` when no `hold_repo` is configured (a hold that is kept and shown elsewhere, such as on an approvals page, needs no desk item).   |
|-----------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`UNDER_TEST_ENV`](#pubcheck.hold.desk.UNDER_TEST_ENV) | A test suite that means to file desk items (with its own `gh`) sets this to 1.                                                                                                                           |

### Functions

| [`approve`](#pubcheck.hold.desk.approve)(key, \*[, now])                            | Approve, once, the post held under `key`: the next send of the same text to the same target passes.                                                           |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`file_hold`](#pubcheck.hold.desk.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.                                                                           |
| [`resolve_hold`](#pubcheck.hold.desk.resolve_hold)(key, outcome, \*[, budget])           | Close out a desk item: its body is cut down to the target, the key and the `outcome` (the held text is no longer needed there); an ignored one is closed too. |
| [`trial_reason`](#pubcheck.hold.desk.trial_reason)(target)                               | Why a hold for `target` is a trial that gets no desk item; `None` for a real one.                                                                             |

### pubcheck.hold.desk.NO_HOLD_REPO *= 'no hold_repo is configured'*

[`file_hold()`](#pubcheck.hold.desk.file_hold)’s `reason` when no `hold_repo` is configured (a hold that is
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
