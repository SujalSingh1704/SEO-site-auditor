import pytest

from checks import CHECKS
from core.rulebook import load_rulebook
from tests.conftest import make_ctx

RB = load_rulebook("config/rulebook.yaml")
PARAMS = {r["check"]: r.get("params", {})
          for spec in RB["agents"].values() for r in spec["rules"]}


def run(check, html, **kw):
    return CHECKS[check](make_ctx(html, **kw), PARAMS.get(check, {}))


def page(head="", body=""):
    return f"<html><head>{head}</head><body>{body}</body></html>"


WORDS = lambda n: " ".join(["word"] * n)  # noqa: E731


# ---------- SEO ----------
def test_title_length():
    assert run("title_length", page("<title>" + "x" * 45 + "</title>"))[0]
    assert not run("title_length", page("<title>Hi</title>"))[0]


def test_meta_description():
    assert run("meta_description", page(f'<meta name="description" content="{"d" * 100}">'))[0]
    assert not run("meta_description", page('<meta name="description" content="short">'))[0]


def test_single_h1():
    assert run("single_h1", page(body="<h1>A</h1>"))[0]
    assert not run("single_h1", page(body="<h1>A</h1><h1>B</h1>"))[0]


def test_heading_order():
    assert run("heading_order", page(body="<h1>A</h1><h2>B</h2><h3>C</h3><h2>D</h2>"))[0]
    assert not run("heading_order", page(body="<h1>A</h1><h3>C</h3>"))[0]


def test_canonical():
    assert run("canonical", page('<link rel="canonical" href="https://site.test/">'))[0]
    assert not run("canonical", page())[0]


def test_img_alt():
    assert run("img_alt", page(body='<img src="a.png" alt="A">'))[0]
    assert not run("img_alt", page(body='<img src="a.png" alt="A"><img src="b.png">'))[0]


def test_html_lang():
    assert run("html_lang", '<html lang="en"><body></body></html>')[0]
    assert not run("html_lang", page())[0]


def test_viewport():
    assert run("viewport", page('<meta name="viewport" content="width=device-width">'))[0]
    assert not run("viewport", page())[0]


def test_not_noindex():
    assert run("not_noindex", page())[0]
    assert not run("not_noindex", page('<meta name="robots" content="noindex, follow">'))[0]


def test_word_count():
    assert run("word_count", page(body=f"<p>{WORDS(320)}</p>"))[0]
    assert not run("word_count", page(body=f"<p>{WORDS(50)}</p>"))[0]


# ---------- GEO ----------
def test_answer_first():
    assert run("answer_first", page(body=f"<p>{WORDS(40)}</p><p>{WORDS(200)}</p>"))[0]
    assert not run("answer_first", page(body=f"<p>{WORDS(90)}</p>"))[0]


def test_stats_present():
    assert run("stats_present", page(body="<p>Up 45% in 2026, from 1,200 to 3.5 million.</p>"))[0]
    assert not run("stats_present", page(body="<p>Many people like it.</p>"))[0]


def test_outbound_citations_counts_only_other_hosts():
    two_out = '<a href="https://a.org/x">a</a><a href="https://b.org/y">b</a>'
    assert run("outbound_citations", page(body=two_out))[0]
    internal = '<a href="/about">a</a><a href="https://site.test/x">b</a><a href="https://a.org">c</a>'
    assert not run("outbound_citations", page(body=internal))[0]


def test_author_byline():
    assert run("author_byline", page('<meta name="author" content="Jane">'))[0]
    jsonld = '<script type="application/ld+json">{"@type":"Article","author":{"@type":"Person","name":"J"}}</script>'
    assert run("author_byline", page(jsonld))[0]
    assert not run("author_byline", page())[0]


def test_freshness():
    assert run("freshness", page(body='<time datetime="2026-11-01">Nov</time>'))[0]
    jsonld = '<script type="application/ld+json">{"@type":"Article","dateModified":"2026-11-01"}</script>'
    assert run("freshness", page(jsonld))[0]
    assert not run("freshness", page())[0]


def test_question_headings():
    assert run("question_headings", page(body="<h2>What is GEO?</h2><h2>How does it work?</h2>"))[0]
    assert not run("question_headings", page(body="<h2>What is GEO?</h2><h2>Details</h2>"))[0]


def test_short_paragraphs():
    assert run("short_paragraphs", page(body=f"<p>{WORDS(50)}</p><p>{WORDS(60)}</p>"))[0]
    assert not run("short_paragraphs", page(body=f"<p>{WORDS(150)}</p>"))[0]


def test_lists_tables():
    assert run("lists_tables", page(body="<ul><li>a</li></ul>"))[0]
    assert run("lists_tables", page(body="<table><tr><td>a</td></tr></table>"))[0]
    assert not run("lists_tables", page(body="<p>a</p>"))[0]


# ---------- robustness (Review Focus 3) ----------
@pytest.mark.parametrize("html,ctype", [("", "text/html"), ("%PDF-1.7 binary", "application/pdf")])
def test_all_checks_survive_empty_page(html, ctype):
    ctx = make_ctx(html, content_type=ctype)
    for name, fn in CHECKS.items():
        out = fn(ctx, PARAMS.get(name, {}))
        assert isinstance(out, tuple) and len(out) == 3, name
        assert isinstance(out[0], bool) and isinstance(out[1], str) and isinstance(out[2], str), name


def test_non_html_context_is_empty():
    ctx = make_ctx("%PDF-1.7 <title>nope</title>", content_type="application/pdf")
    assert ctx.html == "" and ctx.title == "" and ctx.text == ""


def test_visible_text_excludes_head():
    ctx = make_ctx("<html><head><title>Secret Title</title></head><body><p>Body only.</p></body></html>")
    assert "Secret" not in ctx.text and ctx.text == "Body only."
