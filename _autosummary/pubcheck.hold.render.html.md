# pubcheck.hold.render

What a desk item says: the redacted text, its title, the key two holds share, the body.

Pure text in, text out: nothing here reads state or asks GitHub. [`redact()`](#pubcheck.hold.render.redact) replaces
credential-shaped strings; [`hold_key()`](#pubcheck.hold.render.hold_key) is what makes two holds the same desk item;
[`hold_body()`](#pubcheck.hold.render.hold_body) is the issue body.

```pycon
>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
```

### Module Attributes

| [`MARKER`](#pubcheck.hold.render.MARKER)     | The comment in a desk item's body that carries its [`hold_key()`](#pubcheck.hold.render.hold_key).   |
|-------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`LOCAL_ONLY`](#pubcheck.hold.render.LOCAL_ONLY) | What a desk item shows in place of the text when the hold repo is shared.                                         |
| [`PEM_BLOCK`](#pubcheck.hold.render.PEM_BLOCK)  | A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).                            |
| [`WITHHELD`](#pubcheck.hold.render.WITHHELD)   | What a desk item shows instead of a text whose credential only the scanner found.                                 |

### Functions

| [`hold_body`](#pubcheck.hold.render.hold_body)(verdict, \*, target, text, title[, ...])   | The desk item's body: why it was held, what would have been published, and the key.   |
|-------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| [`hold_key`](#pubcheck.hold.render.hold_key)(verdict, target)                            | What makes two holds the same desk item: the same text to the same target.            |
| [`hold_title`](#pubcheck.hold.render.hold_title)(target, title)                            | `held: <target>: <title>`, short enough for a desk card.                              |
| [`redact`](#pubcheck.hold.render.redact)(text)                                         | `text` with every credential-shaped string replaced by its pattern's name.            |

### pubcheck.hold.render.LOCAL_ONLY *= '[not copied: the hold repo is shared, so the text stays in the local store]'*

What a desk item shows in place of the text when the hold repo is shared.

### pubcheck.hold.render.MARKER *= 'pubcheck-hold'*

The comment in a desk item’s body that carries its [`hold_key()`](#pubcheck.hold.render.hold_key).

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
