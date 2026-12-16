# pubcheck.hold

A held post becomes a desk item: an issue in a private repo, labelled for the desk.

Three modules, one public surface (everything here is importable from `pubcheck.hold`):

- [`render`](pubcheck.hold.render.html.md#module-pubcheck.hold.render): the text of a desk item (redaction, title, key, body); pure.
- [`store`](pubcheck.hold.store.html.md#module-pubcheck.hold.store): the local ledger of holds and the one-time approvals.
- [`desk`](pubcheck.hold.desk.html.md#module-pubcheck.hold.desk): filing the issue ([`file_hold()`](#pubcheck.hold.file_hold)), accepting and closing it.

```pycon
>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
```

### Functions

| [`approve`](#pubcheck.hold.approve)(key, \*[, now])                            | Approve, once, the post held under `key`: the next send of the same text to the same target passes.                                                                                                                                                                                                |
|-----------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [`consume_approval`](#pubcheck.hold.consume_approval)(key, \*[, now])                   | Whether `key` was approved (and not expired); the approval is used up either way.                                                                                                                                                                                                                  |
| [`file_hold`](#pubcheck.hold.file_hold)(verdict, \*, target, text[, title, ...]) | File (or find) the desk item for a held post; `{"filed": bool, "url"?, "reason"?}`.                                                                                                                                                                                                                |
| [`grant_approval`](#pubcheck.hold.grant_approval)(key, \*[, now])                     | Record an approval for `key` (see [`pubcheck.hold.approve()`](#pubcheck.hold.approve)).                                                                                                                                                                                       |
| [`hold_body`](#pubcheck.hold.hold_body)(verdict, \*, target, text, title[, ...]) | The desk item's body: why it was held, what would have been published, and the key.                                                                                                                                                                                                                |
| [`hold_key`](#pubcheck.hold.hold_key)(verdict, target)                          | What makes two holds the same desk item: the same text to the same target.                                                                                                                                                                                                                         |
| [`hold_title`](#pubcheck.hold.hold_title)(target, title)                          | `held: <target>: <title>`, short enough for a desk card.                                                                                                                                                                                                                                           |
| [`redact`](#pubcheck.hold.redact)(text)                                       | `text` with every credential-shaped string replaced by its pattern's name.                                                                                                                                                                                                                         |
| [`resolve_hold`](#pubcheck.hold.resolve_hold)(key, outcome, \*[, budget])           | Close out a desk item: its body is cut down to the target, the key and the `outcome` (the held text is no longer needed there); an ignored one is closed too.                                                                                                                                      |
| [`scanner_found`](#pubcheck.hold.scanner_found)(verdict)                             | Whether the external secret scanner found a credential in the post, one that [`redact()`](#pubcheck.hold.redact) may not be able to locate.                                                                                                                                  |
| [`shown_text`](#pubcheck.hold.shown_text)(verdict, text)                          | `text` as a desk item may show it: [`redact()`](#pubcheck.hold.redact)-ed, or `WITHHELD` whole when the external scanner found a credential ([`scanner_found()`](#pubcheck.hold.scanner_found)), since the redaction patterns cannot be relied on to find it. |

### pubcheck.hold.approve(key, `*`, now=None)

Approve, once, the post held under `key`: the next send of the same text to the
same target passes. False when no hold has that key.

The key ([`hold_key()`](#pubcheck.hold.hold_key)) binds the target and the exact text, so a reworded post
is not approved. The approval is consumed by [`consume_approval()`](#pubcheck.hold.consume_approval) and expires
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

Record an approval for `key` (see [`pubcheck.hold.approve()`](#pubcheck.hold.approve)).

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
[`redact()`](#pubcheck.hold.redact) may not be able to locate.

```pycon
>>> scanner_found(Verdict("flag", findings=[("credential", "betterleaks:aws")]))
True
>>> scanner_found(Verdict("flag", findings=[("credential", "github_token")]))
False
```

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.shown_text(verdict, text)

`text` as a desk item may show it: [`redact()`](#pubcheck.hold.redact)-ed, or `WITHHELD` whole
when the external scanner found a credential ([`scanner_found()`](#pubcheck.hold.scanner_found)), since the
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

| [`desk`](pubcheck.hold.desk.html.md#module-pubcheck.hold.desk)     | The desk: filing a held post as an issue in the private hold repo, and closing it out.   |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| [`render`](pubcheck.hold.render.html.md#module-pubcheck.hold.render) | What a desk item says: the redacted text, its title, the key two holds share, the body.  |
| [`store`](pubcheck.hold.store.html.md#module-pubcheck.hold.store)   | The local store of holds: the ledger of what was held and the one-time approvals.        |
