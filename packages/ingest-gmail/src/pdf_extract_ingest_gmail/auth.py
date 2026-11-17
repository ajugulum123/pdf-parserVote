"""Parse ``Authentication-Results`` headers into an :class:`AuthResults`.

SPF, DKIM and DMARC must be verified from the receiving MTA's
``Authentication-Results`` header — **not** inferred from the From domain, which a
spoofer controls. A message may carry several such headers (one per hop); we take, per
method, the first status seen scanning the headers in order (the trusted boundary MTA's
header is conventionally first / topmost). Unknown method tokens map to
:attr:`AuthStatus.UNKNOWN`; an absent method stays :attr:`AuthStatus.NONE`.
"""

import re
from collections.abc import Iterable

from pdf_extract_ingest_gmail.models import AuthResults, AuthStatus

# e.g. "spf=pass", "dkim = fail", "dmarc=pass" (case-insensitive, tolerant of spaces).
_METHOD_RE = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*([a-zA-Z]+)", re.IGNORECASE)

_STATUSES = {status.value for status in AuthStatus}


def _to_status(token: str) -> AuthStatus:
    token = token.lower()
    if token in _STATUSES:
        return AuthStatus(token)
    return AuthStatus.UNKNOWN


def parse_authentication_results(headers: Iterable[str]) -> AuthResults:
    """Return the SPF/DKIM/DMARC results found across ``headers``."""
    values = tuple(headers)
    found: dict[str, AuthStatus] = {}
    for header in values:
        for method, token in _METHOD_RE.findall(header):
            found.setdefault(method.lower(), _to_status(token))
    return AuthResults(
        spf=found.get("spf", AuthStatus.NONE),
        dkim=found.get("dkim", AuthStatus.NONE),
        dmarc=found.get("dmarc", AuthStatus.NONE),
        raw=values,
    )
