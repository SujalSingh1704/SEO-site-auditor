"""Optional LLM (Groq via the OpenAI-compatible API). Explains; never scores."""
from __future__ import annotations

import json
import os
import re

from core.models import AgentResult, Finding, PageContext

BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-20b"
NOTE_OFF = "AI explanations off: no API key"
NOTE_FAIL = "AI explanations unavailable for this agent"


class LLM:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, base_url: str = BASE_URL,
                 timeout: float = 30):
        from openai import OpenAI

        self.model = model
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=1)

    def complete(self, prompt: str) -> str:
        resp = self._client.chat.completions.create(
            model=self.model, messages=[{"role": "user", "content": prompt}], temperature=0.2)
        return resp.choices[0].message.content or ""


def get_llm() -> LLM | None:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None
    return LLM(key, os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODEL)


def _parse_json_array(raw: str) -> list:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I)
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        raise ValueError("no JSON array in reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, list):
        raise ValueError("reply is not a list")
    return data


def recommend(llm: LLM | None, agent: str, rule_ids: set[str], findings: list[Finding],
              ctx: PageContext) -> tuple[list[dict], str | None]:
    failed = [f for f in findings if not f.passed]
    if llm is None:
        return [], NOTE_OFF
    if not failed:
        return [], None
    lines = "\n".join(f"- {f.rule_id}: {f.title} (found: {f.value}; expected: {f.expected})" for f in failed)
    prompt = (
        f"You are the {agent.upper()} agent in a governed website audit.\n"
        "These rulebook checks FAILED for the page:\n"
        f"{lines}\n\n"
        f"Page title: {ctx.title}\nH1: {' | '.join(ctx.h1s)}\n"
        f"Page text (personal data already redacted, first 1500 chars):\n{ctx.text[:1500]}\n\n"
        "Return ONLY a JSON array of 2 to 4 objects: "
        '[{"rule_id": "<one of the failed rule ids above>", "text": "<one concrete fix, max 2 sentences>"}]. '
        "Never promise rankings or results. No other text."
    )
    try:
        items = _parse_json_array(llm.complete(prompt))
    except Exception:  # noqa: BLE001 - any LLM failure degrades to rule results only
        return [], NOTE_FAIL
    recs = []
    for item in items:
        if isinstance(item, dict) and item.get("rule_id") in rule_ids and isinstance(item.get("text"), str):
            recs.append({"rule_id": item["rule_id"], "text": item["text"].strip()[:400]})
    return recs[:4], None


def summarize(llm: LLM | None, overall: int | None, band: str,
              results: dict[str, AgentResult]) -> str | None:
    if llm is None:
        return None
    lines = []
    for r in results.values():
        failed = ", ".join(f"{f.rule_id} {f.title}" for f in r.findings if not f.passed) or "none"
        lines.append(f"- {r.name}: score {r.score if r.score is not None else 'n/a'}; failed: {failed}")
    prompt = (
        f"Overall search visibility score: {overall} ({band}).\n" + "\n".join(lines) + "\n\n"
        "Write a 3-4 sentence executive summary for the site owner: the biggest strengths, "
        "the most important fixes (cite rule ids), and what to do first. "
        "Never promise rankings or guaranteed results. Plain text only."
    )
    try:
        text = llm.complete(prompt).strip()
    except Exception:  # noqa: BLE001
        return None
    return text[:1200] or None
