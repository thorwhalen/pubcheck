# pubcheck.hold

A held post becomes a desk item: an issue in a private repo, labelled for the desk.

When an unattended writer’s text is held (flagged, or the check unavailable), nothing is
lost and nothing is refused silently: [`file_hold()`](#pubcheck.hold.file_hold) opens one issue in the hold repo
(setting `hold_repo`, by default the desk’s own private repo) with the label the desk
reads (`hold_label`, by default `escalate`), carrying the target, the title, the text
and the categories, so the owner can publish it as is, edit it, or drop it.

The hold repo receives the text, so it must be private: [`file_hold()`](#pubcheck.hold.file_hold) asks GitHub
(never a cache) just before filing, and files nothing when it is public or unknown, or
when no `hold_repo` is configured. Credential-shaped strings are redacted from the copy
([`redact()`](#pubcheck.hold.redact)). The same text held twice (a retry) is filed once: the body carries the
text’s hash, and an open issue with that hash is reused.

```pycon
>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
```

### Module Attributes

| [`APPROVAL_SECONDS`](#pubcheck.hold.APPROVAL_SECONDS)   | How long an approval ([`approve()`](#pubcheck.hold.approve)) stays valid, in seconds.   |
|---------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| [`LOCAL_ONLY`](#pubcheck.hold.LOCAL_ONLY)         | What a desk item shows in place of the text when the hold repo is shared.                                    |
| [`PEM_BLOCK`](#pubcheck.hold.PEM_BLOCK)          | A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).                       |
| [`WITHHELD`](#pubcheck.hold.WITHHELD)           | What a desk item shows instead of a text whose credential only the scanner found.                            |

### Functions

| [`approve`](#pubcheck.hold.approve)(key, \*[, now])                            | Approve, once, the post held under `key`: the next send of the same text to the same target passes.                                                           |
|-----------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`consume_approval`](#pubcheck.hold.consume_approval)(key, \*[, now])                   | Whether `key` was approved (and not expired); the approval is used up either way.                                                                             |
| [`file_hold`](#pubcheck.hold.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.                                                                           |
| [`hold_body`](#pubcheck.hold.hold_body)(verdict, \*, target, text, title[, ...]) | The desk item's body: why it was held, what would have been published, and the key.                                                                           |
| [`hold_key`](#pubcheck.hold.hold_key)(verdict, target)                          | What makes two holds the same desk item: the same text to the same target.                                                                                    |
| [`hold_title`](#pubcheck.hold.hold_title)(target, title)                          | `held: <target>: <title>`, short enough for a desk card.                                                                                                      |
| [`redact`](#pubcheck.hold.redact)(text)                                       | `text` with every credential-shaped string replaced by its pattern's name.                                                                                    |
| [`resolve_hold`](#pubcheck.hold.resolve_hold)(key, outcome, \*[, budget])           | Close out a desk item: its body is cut down to the target, the key and the `outcome` (the held text is no longer needed there); an ignored one is closed too. |

### pubcheck.hold.APPROVAL_SECONDS *= 604800*

How long an approval ([`approve()`](#pubcheck.hold.approve)) stays valid, in seconds.

### pubcheck.hold.LOCAL_ONLY *= '[not copied: the hold repo is shared, so the text stays in the local store]'*

What a desk item shows in place of the text when the hold repo is shared.

### pubcheck.hold.PEM_BLOCK *= re.compile('-----BEGIN [A-Z ]\*PRIVATE KEY-----.\*?(?:-----END [A-Z ]\*PRIVATE KEY-----|\\\\Z)', re.DOTALL)*

A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).

### pubcheck.hold.WITHHELD *= '[withheld: a secret scanner found a credential here; read the post at its source]'*

What a desk item shows instead of a text whose credential only the scanner found.

### pubcheck.hold.approve(key, , now=None)

Approve, once, the post held under `key`: the next send of the same text to the
same target passes. False when no hold has that key.

The key ([`hold_key()`](#pubcheck.hold.hold_key)) binds the target and the exact text, so a reworded post
is not approved. The approval is consumed by [`consume_approval()`](#pubcheck.hold.consume_approval) and expires
after [`APPROVAL_SECONDS`](#pubcheck.hold.APPROVAL_SECONDS).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.consume_approval(key, , now=None)

Whether `key` was approved (and not expired); the approval is used up either way.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.file_hold(verdict, , target, text, title=None, more=(), config=None, budget=None, unshared=False)

File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`. Never raises.

`unshared` is for a post whose text must not reach anyone but the owner (a client’s
repository): the text is copied into the hold repo only when it has no outside
collaborators and no teams; otherwise the item names only the target, the reasons and
the key, and the text stays in the local store (`local_only` in the answer).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### pubcheck.hold.hold_body(verdict, , target, text, title, more=(), local_only=False, accept=False)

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

### pubcheck.hold.resolve_hold(key, outcome, , budget=None)

Close out a desk item: its body is cut down to the target, the key and the
`outcome` (the held text is no longer needed there); an ignored one is closed too.

Never raises. Returns `{"resolved": bool, "reason"?}`.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)
