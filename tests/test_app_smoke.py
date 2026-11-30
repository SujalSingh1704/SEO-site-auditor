from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def _all_text(at):
    parts = [e.value for e in at.error] + [m.value for m in at.markdown] + [s.value for s in at.success]
    parts += [m.label for m in at.metric] + [c.value for c in at.caption]
    return "\n".join(str(p) for p in parts)


def _ai_off(at):
    t = at.toggle(key="ai")
    if not t.disabled:  # disabled when no GROQ_API_KEY is configured
        t.set_value(False).run()


def _select_sample(at):
    at.radio(key="mode").set_value("Sample page").run()
    _ai_off(at)


def test_app_renders_without_exceptions():
    at = _app()
    assert not at.exception
    assert "Rulebook" in _all_text(at) or any("Rulebook" in s.value for s in at.subheader)


def test_sample_run_without_consent_shows_block():
    at = _app()
    _select_sample(at)
    at.button(key="run").click().run()
    assert not at.exception
    assert "GOV-02" in "\n".join(e.value for e in at.error)


def test_sample_run_with_consent_shows_score():
    at = _app()
    _select_sample(at)
    at.checkbox(key="consent").check().run()
    at.button(key="run").click().run()
    assert not at.exception
    assert any(m.label == "Overall" for m in at.metric)


def test_http_url_blocked_by_gov03():
    at = _app()
    _ai_off(at)
    at.text_input(key="url").input("http://example.com").run()
    at.checkbox(key="consent").check().run()
    at.button(key="run").click().run()
    assert not at.exception
    assert "GOV-03" in "\n".join(e.value for e in at.error)


def test_disabling_rule_changes_hash():
    at = _app()
    before = _all_text(at)
    at.checkbox(key="rule_GEO-01").uncheck().run()
    after = _all_text(at)
    assert not at.exception
    assert before != after


def test_rulebook_rule_without_id_shows_gov01_not_traceback(tmp_path, monkeypatch):
    src = (Path(APP).parent / "config" / "rulebook.yaml").read_text(encoding="utf-8")
    broken = src.replace("{ id: SEO-01, ", "{ ", 1)
    p = tmp_path / "rulebook.yaml"
    p.write_text(broken, encoding="utf-8")
    monkeypatch.setenv("RULEBOOK_PATH", str(p))
    at = _app()
    assert not at.exception
    assert "GOV-01" in "\n".join(e.value for e in at.error)
