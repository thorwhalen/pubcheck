# pubcheck.named

Which repositories a text names, the surest to be one first.

A text is full of `a/b` that is no repository (a file, a package scope, “and/or”), and
asking GitHub costs time, so [`named_slugs()`](#pubcheck.named.named_slugs) ranks what it finds and its caller asks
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
