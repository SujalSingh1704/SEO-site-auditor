"""Pre-flight governance: runs before anything is fetched."""
from __future__ import annotations

from core.fetcher import check_url_policy
from core.models import GovResult
from governance.common import make_result, params

CHECK_NAMES = {"rulebook_integrity", "consent", "input_type", "domain_policy", "rate_limit",
               # enforced during fetch / prepare, but declared in the pre-flight list
               "size_limit", "robots_respect", "pii_scan"}


def normalize_url(raw: str) -> str:
    return (raw or "").strip()


def blocked_by(results: list[GovResult]) -> GovResult | None:
    return next((r for r in results if r.severity == "block" and not r.passed), None)


def run_preflight(rb: dict, validation_errors: list[str], url: str, consent: bool,
                  run_times: list[float], now: float, resolve_dns: bool) -> list[GovResult]:
    out: list[GovResult] = []

    def add(rule_id: str, passed: bool, detail: str) -> bool:
        out.append(make_result(rb, rule_id, passed, detail, "preflight"))
        return blocked_by(out) is None

    if validation_errors:
        add("GOV-01", False, "Rulebook rejected: " + "; ".join(validation_errors[:5]))
        return out
    if not add("GOV-01", True, "Rulebook loaded, schema valid, governance rules locked"):
        return out

    if not add("GOV-02", bool(consent),
               "Operator confirmed permission" if consent else "Tick the permission box to confirm you may audit this site"):
        return out

    deny = params(rb, "GOV-04").get("deny", [])
    ok, rule_id, detail = check_url_policy(url, deny, resolve_dns)
    if not ok and rule_id == "GOV-03":
        add("GOV-03", False, detail)
        return out
    add("GOV-03", True, "https URL")
    if not add("GOV-04", ok, detail):
        return out

    limit = int(params(rb, "GOV-08").get("maxRunsPerMinute", 5))
    recent = sum(1 for t in run_times if t >= now - 60)
    add("GOV-08", recent < limit,
        f"{recent} runs in the last minute (limit {limit})" if recent >= limit
        else f"{recent + 1} of {limit} runs this minute")
    return out
