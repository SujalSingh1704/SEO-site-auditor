from agents.judge import band, overall_score
from agents.llm import get_llm, recommend, summarize
from agents.runner import AGENTS, run_agent
from core.models import AgentResult, Finding
from core.rulebook import agent_rules, apply_overrides, load_rulebook
from tests.conftest import make_ctx

RB = load_rulebook("config/rulebook.yaml")


def seo_page(title="T" * 45):
    words = " ".join(["word"] * 320)
    return (
        f'<html lang="en"><head><title>{title}</title>'
        f'<meta name="description" content="{"d" * 100}">'
        '<meta name="viewport" content="width=device-width">'
        '<link rel="canonical" href="https://site.test/"></head>'
        f'<body><h1>Main</h1><h2>Sub</h2><img src="a.png" alt="A"><p>{words}</p></body></html>'
    )


class FakeLLM:
    def __init__(self, reply=None, exc=None):
        self.reply, self.exc, self.prompts = reply, exc, []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.exc:
            raise self.exc
        return self.reply


def test_agents_tuple():
    assert AGENTS == ("seo", "geo", "aeo", "ado", "sco")


def test_run_agent_all_pass_scores_100():
    res = run_agent("seo", make_ctx(seo_page()), RB, None)
    assert res.score == 100 and len(res.findings) == 10
    assert all(f.passed for f in res.findings)


def test_run_agent_scores_by_weight():
    res = run_agent("seo", make_ctx(seo_page(title="Hi")), RB, None)
    failed = [f.rule_id for f in res.findings if not f.passed]
    assert failed == ["SEO-01"]
    assert res.score == round(100 * 18 / 21)  # SEO-01 weight 3 of 21
    assert res.name == "SEO Agent" and res.agent == "seo"


def test_all_rules_disabled_gives_none_and_is_excluded():
    seo_ids = {r["id"] for r in agent_rules(RB, "seo")}
    rb = apply_overrides(RB, seo_ids)
    res = run_agent("seo", make_ctx(seo_page()), rb, None)
    assert res.score is None and res.findings == []
    others = {"seo": res, "geo": AgentResult("geo", "GEO", 50, [], [], None),
              "aeo": AgentResult("aeo", "AEO", 70, [], [], None)}
    assert overall_score(others) == 60


def test_overall_all_none():
    assert overall_score({"seo": AgentResult("seo", "S", None, [], [], None)}) is None


def _failed():
    return [Finding("SEO-01", "Title", False, "2 chars", "30-60", 3)]


def test_recommend_filters_unknown_rule_ids():
    llm = FakeLLM('```json\n[{"rule_id":"SEO-01","text":"Lengthen the title."},'
                  '{"rule_id":"SEO-99","text":"bogus"},{"rule_id":"GEO-01","text":"other agent"}]\n```')
    recs, note = recommend(llm, "seo", {"SEO-01", "SEO-02"}, _failed(), make_ctx(seo_page("Hi")))
    assert recs == [{"rule_id": "SEO-01", "text": "Lengthen the title."}]
    assert note is None
    assert "SEO-01" in llm.prompts[0]


def test_recommend_handles_non_json_and_exception():
    ctx = make_ctx(seo_page("Hi"))
    for llm in (FakeLLM("Sure! Here are tips."), FakeLLM(exc=TimeoutError("slow"))):
        recs, note = recommend(llm, "seo", {"SEO-01"}, _failed(), ctx)
        assert recs == [] and note == "AI explanations unavailable for this agent"


def test_recommend_skips_llm_when_nothing_failed():
    llm = FakeLLM("[]")
    recs, note = recommend(llm, "seo", {"SEO-01"}, [Finding("SEO-01", "t", True, "", "", 3)],
                           make_ctx(seo_page()))
    assert recs == [] and llm.prompts == []


def test_no_llm_note(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert get_llm() is None
    recs, note = recommend(None, "seo", {"SEO-01"}, _failed(), make_ctx(seo_page("Hi")))
    assert recs == [] and note == "AI explanations off: no API key"


def test_get_llm_with_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "some/model")
    llm = get_llm()
    assert llm is not None and llm.model == "some/model"


def test_prompt_uses_redacted_text():
    llm = FakeLLM("[]")
    ctx = make_ctx("<html><body><h1>X</h1><p>Mail me at a@b.co please.</p></body></html>")
    recommend(llm, "seo", {"SEO-01"}, _failed(), ctx)
    assert "a@b.co" not in llm.prompts[0]


def test_summarize():
    results = {"seo": AgentResult("seo", "SEO Agent", 80, [], [], None)}
    assert summarize(FakeLLM("Good page."), 80, "Fair", results) == "Good page."
    assert summarize(FakeLLM(exc=RuntimeError()), 80, "Fair", results) is None
    assert summarize(None, 80, "Fair", results) is None


def test_band_thresholds():
    assert band(85, RB) == "Strong"
    assert band(84, RB) == "Fair"
    assert band(65, RB) == "Fair"
    assert band(0, RB) == "Weak"
    assert band(None, RB) == "Not scored"


def test_finding_values_are_redacted():
    html = seo_page().replace('href="https://site.test/"', 'href="https://site.test/?ref=jane@corp.com"')
    res = run_agent("seo", make_ctx(html), RB, None)
    canon = next(f for f in res.findings if f.rule_id == "SEO-05")
    assert "@" not in canon.value
