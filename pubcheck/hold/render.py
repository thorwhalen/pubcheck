"""What a desk item says: the redacted text, its title, the key two holds share, the body.

Pure text in, text out: nothing here reads state or asks GitHub. :func:`redact` replaces
credential-shaped strings, and :func:`shown_text` is a text as a desk item (or an
approvals card) may show it; :func:`hold_key` is what makes two holds the same desk item;
:func:`hold_body` is the issue body.

>>> redact("token: ghp_" + "A1" * 18)
'token: [credential redacted: github_token]'
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from pubcheck.base import text_hash
from pubcheck.core import HINTS, Verdict
from pubcheck.detectors import is_scanner_finding

#: The comment in a desk item's body that carries its :func:`hold_key`.
MARKER = "pubcheck-hold"
#: What a desk item shows in place of the text when the hold repo is shared.
LOCAL_ONLY = "[not copied: the hold repo is shared, so the text stays in the local store]"

#: A whole PEM private key, BEGIN to END (the shared patterns match only the BEGIN line).
PEM_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
)


#: What a desk item shows instead of a text whose credential only the scanner found.
WITHHELD = (
    "[withheld: a secret scanner found a credential here; read the post at its source]"
)


def redact(text: str) -> str:
    r"""``text`` with every credential-shaped string replaced by its pattern's name.

    >>> redact("a -----BEGIN RSA PRIVATE KEY-----\nMIIE\nxyz\n-----END RSA PRIVATE KEY----- b")
    'a [credential redacted: private_key_block] b'
    """
    from openloops.egress import CREDENTIAL_PATTERNS

    text = PEM_BLOCK.sub("[credential redacted: private_key_block]", text)
    for name, pattern in CREDENTIAL_PATTERNS:
        text = pattern.sub(f"[credential redacted: {name}]", text)
    return text


def scanner_found(verdict: Verdict) -> bool:
    """Whether the external secret scanner found a credential in the post, one that
    :func:`redact` may not be able to locate.

    >>> scanner_found(Verdict("flag", findings=[("credential", "betterleaks:aws")]))
    True
    >>> scanner_found(Verdict("flag", findings=[("credential", "github_token")]))
    False
    """
    return any(is_scanner_finding(f) for f in verdict.findings)


def shown_text(verdict: Verdict, text: str) -> str:
    """``text`` as a desk item may show it: :func:`redact`-ed, or :data:`WITHHELD` whole
    when the external scanner found a credential (:func:`scanner_found`), since the
    redaction patterns cannot be relied on to find it.

    >>> shown_text(Verdict("flag"), "token: ghp_" + "A1" * 18)
    'token: [credential redacted: github_token]'
    >>> shown_text(Verdict("flag", findings=[("credential", "x:y")]), "x") == WITHHELD
    True
    """
    return WITHHELD if scanner_found(verdict) else redact(text)


def hold_title(target: str, title: str | None) -> str:
    """``held: <target>: <title>``, short enough for a desk card.

    >>> hold_title("github:o/r", "Fix the thing")
    'held: github:o/r: Fix the thing'
    """
    head = f"held: {target}"
    return f"{head}: {redact(title)}"[:200] if title else head


def hold_key(verdict: Verdict, target: str) -> str:
    """What makes two holds the same desk item: the same text to the same target."""
    return text_hash(target, verdict.text_hash)


def hold_body(
    verdict: Verdict,
    *,
    target: str,
    text: str,
    title: str | None,
    more: Sequence[str] = (),
    local_only: bool = False,
    accept: bool = False,
) -> str:
    """The desk item's body: why it was held, what would have been published, and the key.

    ``local_only`` leaves the text, the title and what is published with it out (the hold
    repo is shared): the body names only the target, the reasons and the key.
    """
    why = (
        [f"- {c}: {HINTS.get(c, c)}" for c in verdict.categories]
        if verdict.decision == "flag"
        else [f"- the check was unavailable: {verdict.reason}"]
    )
    if local_only:
        text, title, more = LOCAL_ONLY, (LOCAL_ONLY if title else title), ()
    else:
        if scanner_found(verdict):
            # a credential only the external scanner knows may be in any of them:
            # redact() cannot find it, so nothing is copied (shown_text withholds the rest)
            more = ()
        text = shown_text(verdict, text)
        title = shown_text(verdict, title) if title else title
    also = (
        # fenced, so an @login in it renders as text and notifies nobody
        [
            "**Also published with it:**",
            "",
            "````",
            *(redact(m) for m in more),
            "````",
            "",
        ]
        if more
        else []
    )
    return "\n".join(
        [
            f"A post to `{target}` ({verdict.visibility}) was held by the publication check, "
            "and nothing was published.",
            "",
            "**Why:**",
            *why,
            "",
            *(
                [
                    "**Accept** (`public-text-guard accept "
                    f"{hold_key(verdict, target)}` in a terminal, then send the same post "
                    "again), **edit** (reword, then send again) or **ignore** "
                    f"(`public-text-guard ignore {hold_key(verdict, target)}`)."
                ]
                if accept
                else [
                    "**Accept** (publish as is, after reading it), **edit** (reword, then "
                    "send again) or **ignore** (close this issue)."
                ]
            ),
            "",
            f"**Title:** {title or '(none)'}",
            "",
            *also,
            "**Text:**",
            "",
            "````",
            text,
            "````",
            "",
            f"<!-- {MARKER}: {hold_key(verdict, target)} -->",
        ]
    )
