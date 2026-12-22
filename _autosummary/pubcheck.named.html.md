# pubcheck.named

Which repositories a text names, the surest to be one first.

A text is full of `a/b` that is no repository (a file, a package scope, “and/or”), and
asking GitHub costs time, so [`named_slugs()`](#pubcheck.named.named_slugs) ranks what it finds and its caller asks
about the first few. It reads the forms people write: a GitHub address (web, API, ssh,
raw), a badge or notebook address that carries one, `owner/repo#12`, an API path, and a
plain `owner/repo`, alone or at the start of a longer path. What reads like random
characters (a key, a checksum) is left out, since asking about it sends it away: a rule
of thumb, which misses a short piece of one and drops a name that looks like one.

```pycon
>>> named_slugs(["see src/main.py, clientco/merger and acme/vault#12. 3/4"])
['acme/vault', 'clientco/merger', 'src/main.py']
>>> named_slugs(["https://github.com/acme/vault.git, x/y/z and me/notes."], owners=["Me"])
['acme/vault', 'me/notes', 'x/y']
```

### Functions

| [`named_slugs`](#pubcheck.named.named_slugs)(texts, \*[, owners])   | The `owner/repo` slugs `texts` name, each once, the surest to be a repository first: in a GitHub address or with an issue number; then by one of `owners` (those already known to have repositories); then a plain `owner/repo`; then the first two parts of a longer path; then two plain words; last what reads like a file, a directory or a package scope.   |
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
