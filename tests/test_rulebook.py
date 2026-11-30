import copy

import pytest

from core.rulebook import (
    RulebookError,
    agent_rules,
    all_rule_ids,
    apply_overrides,
    load_rulebook,
    rulebook_hash,
    validate_rulebook,
)

from checks import CHECKS  # noqa: E402
from governance import GOV_CHECKS  # noqa: E402

KNOWN = set(CHECKS) | GOV_CHECKS


@pytest.fixture
def rb():
    return load_rulebook("config/rulebook.yaml")


def _gov_rule(rb, rule_id):
    for stage in ("preflight", "postflight"):
        for r in rb["governance"][stage]:
            if r["id"] == rule_id:
                return r
    raise KeyError(rule_id)


def test_shipped_rulebook_is_valid(rb):
    assert validate_rulebook(rb, KNOWN) == []


def test_disabled_locked_gov_rule_is_error(rb):
    _gov_rule(rb, "GOV-02")["enabled"] = False
    errors = validate_rulebook(rb, KNOWN)
    assert any("GOV-02" in e for e in errors)


def test_missing_locked_gov_rule_is_error(rb):
    rb["governance"]["preflight"] = [r for r in rb["governance"]["preflight"] if r["id"] != "GOV-04"]
    errors = validate_rulebook(rb, KNOWN)
    assert any("GOV-04" in e for e in errors)


def test_unknown_check_is_error(rb):
    rb["agents"]["seo"]["rules"][0]["check"] = "magic"
    errors = validate_rulebook(rb, KNOWN)
    assert any("magic" in e for e in errors)


def test_duplicate_id_is_error(rb):
    rb["agents"]["geo"]["rules"][0]["id"] = "SEO-01"
    errors = validate_rulebook(rb, KNOWN)
    assert any("SEO-01" in e and "uplicate" in e for e in errors)


def test_override_disables_agent_rule_and_changes_hash(rb):
    original = copy.deepcopy(rb)
    effective = apply_overrides(rb, {"GEO-01"})
    assert "GEO-01" not in {r["id"] for r in agent_rules(effective, "geo")}
    assert "GEO-01" in {r["id"] for r in agent_rules(rb, "geo")}  # input not mutated
    assert rulebook_hash(effective) != rulebook_hash(original)
    assert len(rulebook_hash(effective)) == 64


def test_override_rejects_gov(rb):
    with pytest.raises(ValueError):
        apply_overrides(rb, {"GOV-02"})


def test_all_rule_ids_includes_gov_and_agents(rb):
    ids = all_rule_ids(rb)
    assert {"GOV-01", "GOV-24", "SEO-01", "SCO-06", "ADO-05"} <= ids


def test_load_bad_yaml_raises_rulebook_error(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("governance: [unclosed", encoding="utf-8")
    with pytest.raises(RulebookError):
        load_rulebook(bad)


def test_load_missing_file_raises_rulebook_error(tmp_path):
    with pytest.raises(RulebookError):
        load_rulebook(tmp_path / "nope.yaml")


def test_locked_block_rule_cannot_be_downgraded(rb):
    _gov_rule(rb, "GOV-02")["severity"] = "warn"
    errors = validate_rulebook(rb, KNOWN)
    assert any("GOV-02" in e and "block" in e for e in errors)
