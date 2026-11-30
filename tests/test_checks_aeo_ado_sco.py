import json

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


def ld(obj):
    return f'<script type="application/ld+json">{json.dumps(obj)}</script>'


W = lambda n: " ".join(["word"] * n)  # noqa: E731


# ---------- AEO ----------
def test_faq_content():
    assert run("faq_content", page(ld({"@type": "FAQPage", "mainEntity": []})))[0]
    assert run("faq_content", page(body="<h2>What is X?</h2><p>X is a thing.</p><h2>Why use X?</h2><p>Speed.</p>"))[0]
    assert not run("faq_content", page(body="<h2>What is X?</h2><p>X.</p><h2>Details</h2><p>Y.</p>"))[0]


def test_definition_lead():
    assert run("definition_lead", page(body="<p>GEO is the practice of making content quotable by AI.</p>"))[0]
    assert not run("definition_lead", page(body=f"<p>Welcome to our site.</p><p>{W(10)}</p><p>X is a thing.</p>"))[0]


def test_snippet_answers():
    assert run("snippet_answers", page(body=f"<h2>What is X?</h2><p>{W(50)}</p>"))[0]
    assert not run("snippet_answers", page(body=f"<h2>What is X?</h2><p>{W(10)}</p>"))[0]


def test_steps_structure():
    assert run("steps_structure", page(body="<ol><li>a</li><li>b</li><li>c</li></ol>"))[0]
    assert run("steps_structure", page(ld({"@type": "HowTo", "step": []})))[0]
    assert not run("steps_structure", page(body="<ol><li>a</li></ol>"))[0]


# ---------- ADO ----------
def test_robots_ai_access():
    assert run("robots_ai_access", page(), robots=None)[0]
    assert run("robots_ai_access", page(), robots="User-agent: *\nAllow: /\n")[0]
    assert not run("robots_ai_access", page(), robots="User-agent: GPTBot\nDisallow: /\n")[0]


def test_llms_txt():
    assert run("llms_txt", page(), llms="# Site\n> summary")[0]
    assert not run("llms_txt", page(), llms=None)[0]


def test_sitemap_present():
    assert run("sitemap_present", page(), sitemap="<urlset></urlset>")[0]
    assert not run("sitemap_present", page(), sitemap=None)[0]


def test_no_js_content():
    assert run("no_js_content", page(body=f"<p>{W(200)}</p>"))[0]
    spa = page(body='<div id="root"></div><script>' + "var a=1;" * 2000 + "</script>")
    assert not run("no_js_content", spa)[0]


def test_open_graph():
    head = '<meta property="og:title" content="T"><meta property="og:description" content="D">'
    assert run("open_graph", page(head))[0]
    assert not run("open_graph", page('<meta property="og:title" content="T">'))[0]


# ---------- SCO ----------
def test_jsonld_present():
    assert run("jsonld_present", page(ld({"@type": "WebPage"})))[0]
    assert not run("jsonld_present", page())[0]


def test_schema_type():
    assert run("schema_type", page(ld({"@type": "Article"})))[0]
    assert not run("schema_type", page(ld({"@type": "MadeUpThing"})))[0]


def test_entity_sameas():
    assert run("entity_sameas", page(ld({"@type": "Organization", "sameAs": ["https://x.com/a"]})))[0]
    assert not run("entity_sameas", page(ld({"@type": "Organization", "name": "A"})))[0]


def test_breadcrumb():
    assert run("breadcrumb", page(ld({"@graph": [{"@type": "BreadcrumbList"}]})))[0]
    assert not run("breadcrumb", page(ld({"@type": "WebPage"})))[0]


def test_topic_consistency():
    good = page("<title>Generative engine optimization guide</title>",
                "<h1>Generative engine basics</h1><p>Generative search is changing.</p>")
    assert run("topic_consistency", good)[0]
    bad = page("<title>Welcome</title>", "<h1>Hello there</h1><p>Some text here.</p>")
    assert not run("topic_consistency", bad)[0]


def test_internal_links():
    links = '<a href="/a">a</a><a href="/b">b</a><a href="https://site.test/c">c</a>'
    assert run("internal_links", page(body=links))[0]
    assert not run("internal_links", page(body='<a href="/a">a</a><a href="https://o.org">o</a>'))[0]


def test_every_rulebook_check_is_registered():
    names = {r["check"] for spec in RB["agents"].values() for r in spec["rules"]}
    assert names <= set(CHECKS)
