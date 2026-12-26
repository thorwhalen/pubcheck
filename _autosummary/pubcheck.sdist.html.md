# pubcheck.sdist

The newest source package of a project on PyPI, read in memory: each file’s path and content.

A source package often ships files that nobody thinks of as published (notes, test data, a
local configuration), so [`pubcheck.history`](pubcheck.history.html.md#module-pubcheck.history) reads it beside the repository. Nothing is
installed, unpacked on disk or run. Both addresses are asked through `fetch`, a function
`(url) -> bytes`.

### Module Attributes

| [`PROJECT_NAME`](#pubcheck.sdist.PROJECT_NAME)   | What PyPI accepts as a name.                                  |
|-----------------------------------------------------------------|---------------------------------------------------------------|
| [`MAX_BYTES`](#pubcheck.sdist.MAX_BYTES)      | The most bytes read of a package, and of one file in it.      |
| [`STALL_SECONDS`](#pubcheck.sdist.STALL_SECONDS)  | Seconds without an answer after which a download is given up. |

### Functions

| [`fetch`](#pubcheck.sdist.fetch)(url, \*, end)                    | What `url` holds; `TimeoutError` when it is not all there by the moment `end`.                                                                     |
|-----------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------|
| [`newest_source_package`](#pubcheck.sdist.newest_source_package)(name, \*, fetch) | `(version, address)` of the newest release's source package, the address `None` when that release has none; `None` when PyPI does not know `name`. |
| [`packaged_files`](#pubcheck.sdist.packaged_files)(content)                | `(path, content)` of each file of a source package, without its top folder.                                                                        |
| [`project_name`](#pubcheck.sdist.project_name)(files)                    | The name a repository gives its package; `files` reads one of its files, `""` if absent.                                                           |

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
