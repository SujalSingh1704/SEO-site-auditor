from core.pii import contains_pii, redact
from tests.conftest import make_ctx


def test_redacts_email_and_phone():
    assert redact("mail a@b.co or +1 (555) 123-4567") == (
        "mail [email redacted] or [phone redacted]", 2)


def test_year_and_small_numbers_not_redacted():
    text = "In 2026, 45% of 300 sites changed."
    assert redact(text) == (text, 0)


def test_contains_pii():
    assert contains_pii("x@y.io")
    assert contains_pii("call 020 7946 0958")
    assert not contains_pii("version 1.2.3 released 2026-11-29")


def test_context_redacts_pii():
    ctx = make_ctx("<html><body><p>Write to jane.doe@example.com today.</p></body></html>")
    assert ctx.pii_redactions == 1
    assert "@" not in ctx.text
    assert all("@" not in p for p in ctx.paragraphs)


def test_year_ranges_and_isbn_like_not_phones():
    for text in ("the 2024-2025 season", "from 2019 – 2026", "1999-2001"):
        assert redact(text) == (text, 0), text
