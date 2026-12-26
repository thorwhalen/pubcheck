"""The newest source package of a project on PyPI, read in memory: each file's path and content.

A source package often ships files that nobody thinks of as published (notes, test data, a
local configuration), so :mod:`pubcheck.history` reads it beside the repository. Nothing is
installed, unpacked on disk or run. Both addresses are asked through ``fetch``, a function
``(url) -> bytes``.
"""

from __future__ import annotations

import configparser
import io
import json
import re
import tarfile
import time
import tomllib
import zipfile
from collections.abc import Callable, Iterator
from contextlib import suppress
from functools import partial
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

#: What PyPI accepts as a name.
PROJECT_NAME = re.compile(r"[A-Z0-9]([A-Z0-9._-]*[A-Z0-9])?", re.I | re.A)
PYPI = "https://pypi.org/pypi/{name}/json"
#: The most bytes read of a package, and of one file in it.
MAX_BYTES = 200_000_000
READ_BYTES = 1_000_000
#: Seconds without an answer after which a download is given up.
STALL_SECONDS = 20.0


def fetch(url: str, *, end: float) -> bytes:
    """What ``url`` holds; ``TimeoutError`` when it is not all there by the moment ``end``."""
    parts, size = [], 0
    with urlopen(url, timeout=min(STALL_SECONDS, max(end - time.monotonic(), 1))) as r:
        while part := r.read(READ_BYTES):
            parts.append(part)
            size += len(part)
            if size > MAX_BYTES:
                raise ValueError("too large")
            if time.monotonic() > end:
                raise TimeoutError
    return b"".join(parts)


def project_name(files: Callable[[str], str]) -> str | None:
    """The name a repository gives its package; ``files`` reads one of its files, ``""`` if absent.

    >>> project_name({"pyproject.toml": "[project]\\nname = 'octo-app'"}.get)
    'octo-app'
    >>> project_name({"setup.cfg": "[metadata]\\nname = octo"}.get)
    'octo'
    >>> project_name({}.get) is None
    True
    """
    with suppress(tomllib.TOMLDecodeError, AttributeError):
        data = tomllib.loads(files("pyproject.toml") or "")
        poetry = data.get("tool", {}).get("poetry", {})
        if name := data.get("project", {}).get("name") or poetry.get("name"):
            return str(name)
    with suppress(configparser.Error):
        config = configparser.ConfigParser(interpolation=None)
        config.read_string(files("setup.cfg") or "")
        return config.get("metadata", "name", fallback=None)
    return None


def newest_source_package(name: str, *, fetch: Callable[[str], bytes]):
    """``(version, address)`` of the newest release's source package, the address ``None`` when
    that release has none; ``None`` when PyPI does not know ``name``."""
    try:
        data = json.loads(fetch(PYPI.format(name=quote(name, safe=""))))
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    found = [f["url"] for f in data["urls"] if f["packagetype"] == "sdist"]
    return data["info"]["version"], found[0] if found else None


def packaged_files(content: bytes) -> Iterator[tuple[str, bytes]]:
    """``(path, content)`` of each file of a source package, without its top folder."""
    if zipfile.is_zipfile(io.BytesIO(content)):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for info in archive.infolist():
                if not info.is_dir():
                    size, read = info.file_size, partial(archive.read, info)
                    yield _packaged(info.filename, size, read)
        return
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:*") as archive:
        for member in archive:
            if member.isfile():
                read = archive.extractfile(member).read
                yield _packaged(member.name, member.size, read)


def _packaged(path: str, size: int, read: Callable[[], bytes]) -> tuple[str, bytes]:
    if size > MAX_BYTES:
        raise ValueError("too large")
    return path.partition("/")[2] or path, read()
