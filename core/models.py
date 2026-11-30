"""Shared data types passed between the pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from bs4 import BeautifulSoup


@dataclass
class Finding:
    rule_id: str
    title: str
    passed: bool
    value: str
    expected: str
    weight: int


@dataclass
class GovResult:
    rule_id: str
    title: str
    severity: Literal["block", "warn"]
    passed: bool
    detail: str
    stage: Literal["preflight", "fetch", "prepare", "postflight"]


@dataclass
class AgentResult:
    agent: str
    name: str
    score: int | None
    findings: list[Finding]
    recommendations: list[dict]
    llm_note: str | None


@dataclass
class FetchResult:
    url: str
    status: int
    content_type: str
    html: str
    robots_txt: str | None
    llms_txt: str | None
    sitemap_xml: str | None
    size: int


@dataclass
class PageContext:
    url: str
    html: str
    soup: BeautifulSoup
    text: str
    title: str = ""
    meta_description: str = ""
    html_lang: str = ""
    h1s: list[str] = field(default_factory=list)
    headings: list[tuple[int, str]] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)
    images: list[tuple[str, str]] = field(default_factory=list)
    jsonld: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, str] = field(default_factory=dict)
    robots_txt: str | None = None
    llms_txt: str | None = None
    sitemap_xml: str | None = None
    pii_redactions: int = 0
