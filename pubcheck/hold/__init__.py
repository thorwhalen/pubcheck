"""A held post becomes a desk item: an issue in a private repo, labelled for the desk.

Three modules, one public surface (everything here is importable from ``pubcheck.hold``):

- :mod:`~pubcheck.hold.render`: the text of a desk item (redaction, title, key, body); pure.
- :mod:`~pubcheck.hold.store`: the local ledger of holds and the one-time approvals.
- :mod:`~pubcheck.hold.desk`: filing the issue (:func:`file_hold`), accepting and closing it.

>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
"""

from pubcheck.hold.desk import NO_HOLD_REPO, approve, file_hold, resolve_hold
from pubcheck.hold.render import (
    LOCAL_ONLY,
    MARKER,
    PEM_BLOCK,
    WITHHELD,
    hold_body,
    hold_key,
    hold_title,
    redact,
    scanner_found,
    shown_text,
)
from pubcheck.hold.store import (
    APPROVAL_SECONDS,
    _ledger_read,  # noqa: F401  (the tests read the ledger)
    consume_approval,
    grant_approval,
)

__all__ = [
    "APPROVAL_SECONDS",
    "LOCAL_ONLY",
    "MARKER",
    "NO_HOLD_REPO",
    "PEM_BLOCK",
    "WITHHELD",
    "approve",
    "consume_approval",
    "file_hold",
    "grant_approval",
    "hold_body",
    "hold_key",
    "hold_title",
    "redact",
    "resolve_hold",
    "scanner_found",
    "shown_text",
]
