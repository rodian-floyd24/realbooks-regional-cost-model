"""PII stripping for receipt triage output.

Strip and never export raw PII: card numbers (including last-4), auth/approval
codes, full cardholder names, bank/account numbers. Keep only what cost
modeling needs: merchant, item description, amount, property label, store
city/ZIP. Consistent with the platform's no-raw-private-fields rule.

The functions are deterministic and conservative: when a token *looks like* a
card/auth/account number it is redacted to a fixed placeholder rather than
preserved. Redaction is idempotent (redacting twice yields the same string).
"""

from __future__ import annotations

import re

REDACTION = "[REDACTED]"

# Field names that must never be emitted in any output row.
FORBIDDEN_FIELDS = frozenset(
    {
        "card_number", "card_no", "pan", "card_last4", "last4", "last_4",
        "auth_code", "authorization_code", "approval_code", "approval",
        "cardholder", "cardholder_name", "name_on_card",
        "account_number", "bank_account", "routing_number", "iban",
    }
)

# 13–19 digit card-number-like sequences (allowing spaces/dashes).
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
# "ending in 1234" / "ending 1234" / "xxxx1234" / "****1234" card last-4.
_LAST4_RE = re.compile(
    r"(?ix)\b(?:ending(?:\s+in)?|acct|account|card)\s*[:#]?\s*[x*•\d]*?(\d{4})\b"
    r"|[x*•]{2,}\s*(\d{4})\b"
)
# Auth / approval / reference codes.
_AUTH_RE = re.compile(
    r"(?ix)\b(?:auth(?:orization)?|approval|appr|ref(?:erence)?)\s*(?:code|no\.?|\#|:)?\s*[:#]?\s*([a-z0-9]{4,12})\b"
)
# Routing/account numbers labelled as such.
_ACCT_RE = re.compile(
    r"(?ix)\b(?:routing|aba|account|acct)\s*(?:number|no\.?|\#|:)?\s*[:#]?\s*(\d{6,17})\b"
)


def scrub_text(text: object) -> object:
    """Redact card numbers, last-4, auth codes, and account numbers in free text.

    Non-strings pass through unchanged. Idempotent.
    """
    if not isinstance(text, str) or not text:
        return text
    out = _CARD_RE.sub(REDACTION, text)
    out = _LAST4_RE.sub(lambda m: REDACTION, out)
    out = _AUTH_RE.sub(lambda m: f"auth {REDACTION}", out)
    out = _ACCT_RE.sub(lambda m: f"acct {REDACTION}", out)
    return out


def contains_pii(text: object) -> bool:
    """Heuristic: does the text still contain card/auth/account-looking tokens?"""
    if not isinstance(text, str) or not text:
        return False
    return bool(
        _CARD_RE.search(text)
        or _LAST4_RE.search(text)
        or _AUTH_RE.search(text)
        or _ACCT_RE.search(text)
    )


def scrub_row(row: dict) -> dict:
    """Return a copy of ``row`` with forbidden fields dropped and text scrubbed.

    - Any key in ``FORBIDDEN_FIELDS`` is removed entirely.
    - Every remaining string value is run through :func:`scrub_text`.
    """
    cleaned: dict = {}
    for key, value in row.items():
        if str(key).strip().lower() in FORBIDDEN_FIELDS:
            continue
        cleaned[key] = scrub_text(value) if isinstance(value, str) else value
    return cleaned


def scrub_row_keep_columns(row: dict) -> dict:
    """Scrub every string value in-place-style but keep ALL columns present.

    Used for fixed-schema audit rows (whose column names are never PII field
    names): we redact PII inside text values without dropping any column.
    """
    return {key: (scrub_text(value) if isinstance(value, str) else value) for key, value in row.items()}


def assert_no_pii(rows: list[dict], *, text_fields: tuple[str, ...]) -> None:
    """Raise if any exported row still contains PII in the given text fields."""
    offenders = []
    for i, row in enumerate(rows):
        for field in text_fields:
            if contains_pii(row.get(field)):
                offenders.append((i, field))
        leaked = set(map(str.lower, map(str, row.keys()))) & FORBIDDEN_FIELDS
        if leaked:
            offenders.append((i, f"forbidden_field:{sorted(leaked)}"))
    if offenders:
        raise ValueError(f"PII leak detected in {len(offenders)} place(s): {offenders[:10]}")
