import pytest

from agents.runner import AGENTS
from core.fetcher import FixtureFetcher
from core.rulebook import load_rulebook
from pipeline import graph_dot, run_pipeline

RB = load_rulebook("config/rulebook.yaml")

GOOD_HTML = """<html lang="en"><head><title>Generative engine optimization explained</title>
<meta name="description" content="A practical explanation of generative engine optimization and how to make pages easy to quote.">
</head><body><h1>Generative engine optimization</h1>
<p>Generative engine optimization is the practice of making pages easy for AI to quote. Contact owner@good.example.</p>
<h2>What is it?</h2><p>It is a set of habits.</p></body></html>"""


@pytest.fixture
def site(tmp_path):
    def make(host, html=GOOD_HTML, robots="User-agent: *\nAllow: /\n"):
        d = tmp_path / host
        d.mkdir()
        (d / "index.html").write_text(html, encoding="utf-8")
        if robots is not None:
            (d / "robots.txt").write_text(robots, encoding="utf-8")
        return FixtureFetcher(tmp_path)
    return make


class SpyFetcher:
    resolves_dns = False

    def __init__(self, inner=None, exc=None):
        self.inner, self.exc, self.calls = inner, exc, 0

    def fetch(self, url, **kw):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.inner.fetch(url, **kw)


def run(fetcher, url="https://good.example/", consent=True, errors=None, on_node=None):
    return run_pipeline(url, consent, RB, errors or [], fetcher, None, [], on_node)


def gov_ids(report):
    return {g["rule_id"] for g in report["governance"]}


def test_good_page_completes(site):
    report = run(site("good.example"))
    assert report["status"] == "complete"
    assert set(report["agents"]) == set(AGENTS)
    assert isinstance(report["overall"], int) and report["band"] in {"Strong", "Fair", "Weak"}
    assert len(report["rulebook_hash"]) == 64 and report["rulebook_version"] == "1.0.0"
    assert {"GOV-01", "GOV-02", "GOV-03", "GOV-04", "GOV-07",
            "GOV-20", "GOV-21", "GOV-22", "GOV-23", "GOV-24"} <= gov_ids(report)
    assert report["blocked_by"] is None


def test_pii_is_redacted_and_reported(site):
    report = run(site("good.example"))
    gov07 = next(g for g in report["governance"] if g["rule_id"] == "GOV-07")
    assert gov07["passed"] is False and "1" in gov07["detail"]
    assert "owner@good.example" not in str(report["agents"])


def test_no_consent_never_fetches(site):
    spy = SpyFetcher(site("good.example"))
    report = run(spy, consent=False)
    assert spy.calls == 0
    assert report["status"] == "blocked" and report["blocked_by"]["rule_id"] == "GOV-02"
    assert report["agents"] == {}


def test_invalid_rulebook_blocks(site):
    spy = SpyFetcher(site("good.example"))
    report = run(spy, errors=["Locked governance rule GOV-04 is missing"])
    assert spy.calls == 0 and report["blocked_by"]["rule_id"] == "GOV-01"


def test_robots_block_routes_to_blocked(site):
    f = site("good.example", robots="User-agent: SearchVisibilityAuditor\nDisallow: /\n")
    report = run(f)
    assert report["status"] == "blocked" and report["blocked_by"]["rule_id"] == "GOV-06"
    assert report["agents"] == {}


def test_fetch_error_routes_to_blocked(site):
    report = run(site("good.example"), url="https://missing.example/")
    assert report["status"] == "blocked" and report["blocked_by"]["rule_id"] == "FETCH"


def test_unexpected_exception_returns_report():
    report = run(SpyFetcher(exc=RuntimeError("boom")))
    assert report["status"] == "blocked"
    assert report["blocked_by"]["rule_id"] == "SYSTEM"


def test_on_node_called_for_each_agent(site):
    names = []
    run(site("good.example"), on_node=lambda name, update: names.append(name))
    assert set(AGENTS) <= set(names)
    assert names[0] == "preflight" and names[-1] == "postflight"


def test_disabled_rule_absent_from_report(site):
    from core.rulebook import apply_overrides
    rb = apply_overrides(RB, {"GEO-01"})
    report = run_pipeline("https://good.example/", True, rb, [], site("good.example"), None, [])
    geo_ids = {f["rule_id"] for f in report["agents"]["geo"]["findings"]}
    assert "GEO-01" not in geo_ids and "GEO-02" in geo_ids


def test_graph_dot_mentions_all_nodes():
    dot = graph_dot()
    assert dot.startswith("digraph")
    for node in ("preflight", "fetch", "prepare", *AGENTS, "judge", "postflight", "blocked"):
        assert node in dot
