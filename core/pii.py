"""Detect and redact personal data (emails, phone numbers)."""
from __future__ import annotations

import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# A run that starts with an optional + or (, contains digits separated by spaces,
# dots, dashes or brackets, and ends with a digit.
PHONE_RE = re.compile(r"(?<![\w.])\+?\(?\d[\d\s().-]{5,}\d(?![\w])")
YEAR_RANGE_RE = re.compile(r"^(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$")


def _is_phone(candidate: str) -> bool:
    stripped = candidate.strip()
    if DATE_RE.match(stripped) or YEAR_RANGE_RE.match(stripped):
        return False
    digits = re.sub(r"\D", "", stripped)
    if len(digits) < 7 or len(digits) > 15:
        return False
    # Plain dotted numbers like 1.2.3.4 or 3.14159 are not phone numbers.
    if re.fullmatch(r"[\d.]+", stripped):
        return False
    return True


def redact(text: str) -> tuple[str, int]:
    count = 0

    def _email(_m: re.Match) -> str:
        nonlocal count
        count += 1
        return "[email redacted]"

    text = EMAIL_RE.sub(_email, text)

    def _phone(m: re.Match) -> str:
        nonlocal count
        raw = m.group(0)
        lead = raw[: len(raw) - len(raw.lstrip())]
        trail = raw[len(raw.rstrip()):]
        if not _is_phone(raw):
            return raw
        count += 1
        return f"{lead}[phone redacted]{trail}"

    text = PHONE_RE.sub(_phone, text)
    return text, count


def contains_pii(text: str) -> bool:
    return redact(text)[1] > 0
