"""The local store of holds: the ledger of what was held and the one-time approvals.

Files in the private state folder (the log's folder), keyed by the hold's key. The ledger
keeps the target and the desk item's URL (the held text is dropped once resolved); an
approval is a timestamp, used up by :func:`consume_approval`.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from pubcheck.base import STATE_DIR, STATE_DIR_ENV, write_private

#: How long an approval stays valid, in seconds.
APPROVAL_SECONDS = 7 * 24 * 3600


def _state(*parts: str) -> Path:
    """A path in the private state folder (the log's folder)."""
    return Path(os.environ.get(STATE_DIR_ENV) or STATE_DIR).expanduser().joinpath(*parts)


def _ledger_read(key: str) -> dict:
    """The local record of a hold (``target``, ``url``, ``repo``), or ``{}``."""
    try:
        return json.loads(_state("holds", f"{key}.json").read_text())
    except (OSError, ValueError):
        return {}


def _ledger_write(key: str, **record) -> None:
    write_private(_state("holds", f"{key}.json"), json.dumps(record))


def grant_approval(key: str, *, now: float | None = None) -> None:
    """Record an approval for ``key`` (see :func:`pubcheck.hold.approve`)."""
    write_private(_state("approvals", key), str(now if now is not None else time.time()))


def _forget(key: str, *, approval: bool) -> None:
    """Drop the held text from the local store (what stays: target and desk item), and
    with ``approval`` a pending approval."""
    record = _ledger_read(key)
    if record:
        keep = {k: v for k, v in record.items() if k in ("target", "url", "repo")}
        _ledger_write(key, **keep)
    if approval:
        try:
            _state("approvals", key).unlink()
        except OSError:
            pass


def consume_approval(key: str, *, now: float | None = None) -> bool:
    """Whether ``key`` was approved (and not expired); the approval is used up either way."""
    path = _state("approvals", key)
    try:
        given = float(path.read_text())
        path.unlink()
    except (OSError, ValueError):
        return False
    return (now if now is not None else time.time()) - given <= APPROVAL_SECONDS
