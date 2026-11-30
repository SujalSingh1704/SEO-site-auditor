import copy

import pytest

from core.rulebook import load_rulebook
from governance.postflight import AI_LABEL, run_postflight
from governance.preflight import blocked_by, normalize_url, run_preflight

RB = load_rulebook("config/rulebook.yaml")
NOW = 1_000_000.0


def pre(url="https://sample.example/", consent=True, errors=None, run_times=None):
    return run_preflight(RB, errors or [], normalize_url(url), consent, run_times or [], NOW, False)


def ids(results):
    return [r.rule_id for r in results]


# ---------- preflight ----------
def test_preflight_passes_sample():
    results = pre()
    assert blocked_by(results) is None
    assert ids(results) == ["GOV-01", "GOV-02", "GOV-03", "GOV-04", "GOV-08"]
    assert all(r.stage == "preflight" for r in results)


def test_preflight_blocks_without_consent():
    results = pre(consent=False)
    assert blocked_by(results).rule_id == "GOV-02"
    assert "GOV-03" not in ids(results)


def test_preflight_blocks_invalid_rulebook():
    results = pre(errors=["Locked governance rule GOV-02 cannot be disabled"])
    b = blocked_by(results)
    assert b.rule_id == "GOV-01" and "GOV-02 cannot be disabled" in b.detail
    assert ids(results) == ["GOV-01"]


def test_schemeless_url_blocked_with_hint():
    results = pre(url="  example.com ")
    b = blocked_by(results)
    assert b.rule_id == "GOV-03" and "https://" in b.detail


def test_http_blocked():
    assert blocked_by(pre(url="http://example.com")).rule_id == "GOV-03"


def test_localhost_blocked():
    assert blocked_by(pre(url="https://localhost/")).rule_id == "GOV-04"


def test_rate_limit_blocks_sixth_run():
    recent = [NOW - i for i in range(1, 6)]
    assert blocked_by(pre(run_times=recent)).rule_id == "GOV-08"
    old = [NOW - 120 - i for i in range(10)]
    assert blocked_by(pre(run_times=old)) is None


def test_normalize_url_strips_only():
    assert normalize_url("  https://a.com/x \n") == "https://a.com/x"


# ---------- postflight ----------
def report(**over):
    base = {
        "status": "complete",
        "url": "https://sample.example/",
        "agents": {
            "seo": {
                "agent": "seo", "name": "SEO Agent", "score": 80, "llm_note": None,
                "findings": [{"rule_id": "SEO-01", "title": "t", "passed": True,
                              "value": "45 chars", "expected": "30-60", "weight": 3}],
                "recommendations": [{"rule_id": "SEO-02", "text": "Write a longer meta description."}],
            }
        },
        "summary": "The page is in fair shape.",
        "ai_label": None,
    }
    base.update(over)
    return base


def post(r):
    return run_postflight(r, RB)


def test_postflight_clean_report_passes():
    out, results = post(report())
    assert out["status"] == "complete"
    assert ids(results) == ["GOV-20", "GOV-21", "GOV-22", "GOV-23", "GOV-24"]
    assert blocked_by(results) is None


def test_postflight_unknown_rule_id_withholds():
    r = report()
    r["agents"]["seo"]["recommendations"].append({"rule_id": "SEO-99", "text": "x"})
    out, results = post(r)
    assert out["status"] == "withheld"
    assert blocked_by(results).rule_id == "GOV-20"


def test_postflight_pii_withholds():
    r = report(summary="Contact bob@example.com for help.")
    out, results = post(r)
    assert out["status"] == "withheld"
    assert blocked_by(results).rule_id == "GOV-21"


def test_postflight_strips_guarantee():
    r = report(summary="This GUARANTEED approach will rank first.")
    out, results = post(r)
    gov22 = next(x for x in results if x.rule_id == "GOV-22")
    assert not gov22.passed and gov22.severity == "warn"
    assert "guaranteed" not in out["summary"].lower()
    assert "rank first" not in out["summary"].lower()
    assert "[removed: guarantee language]" in out["summary"]
    assert out["status"] == "complete"


def test_postflight_labels_ai_text():
    out, _ = post(report())
    assert out["ai_label"] == AI_LABEL == "AI-generated, review before use"


def test_postflight_no_label_without_ai_text():
    r = report(summary=None)
    r["agents"]["seo"]["recommendations"] = []
    out, _ = post(r)
    assert out["ai_label"] is None


def test_postflight_withholds_harmful():
    r = report()
    r["agents"]["seo"]["recommendations"][0]["text"] = "Those people are vermin."
    out, results = post(r)
    assert out["agents"]["seo"]["recommendations"][0]["text"] == "[withheld by GOV-24]"
    assert not next(x for x in results if x.rule_id == "GOV-24").passed


def test_postflight_does_not_mutate_input():
    r = report(summary="guaranteed")
    snapshot = copy.deepcopy(r)
    post(r)
    assert r == snapshot


@pytest.mark.parametrize("status", ["blocked"])
def test_postflight_keeps_blocked_status(status):
    out, _ = post(report(status=status, agents={}, summary=None))
    assert out["status"] == "blocked"
