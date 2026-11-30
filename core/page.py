"""Turn a fetched page into the shared, PII-redacted PageContext."""
from __future__ import annotations

import copy
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core.models import FetchResult, PageContext
from core.pii import redact


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _flatten_jsonld(node, out: list[dict]) -> None:
    if isinstance(node, list):
        for item in node:
            _flatten_jsonld(item, out)
    elif isinstance(node, dict):
        if "@graph" in node:
            _flatten_jsonld(node["@graph"], out)
        if "@type" in node:
            out.append(node)


def _is_html(content_type: str) -> bool:
    ct = (content_type or "").lower()
    return ct == "" or "html" in ct


def build_context(fr: FetchResult) -> PageContext:
    common = dict(robots_txt=fr.robots_txt, llms_txt=fr.llms_txt, sitemap_xml=fr.sitemap_xml)
    if not _is_html(fr.content_type):
        return PageContext(url=fr.url, html="", soup=BeautifulSoup("", "html.parser"), text="",
                           **common)

    html = fr.html or ""
    soup = BeautifulSoup(html, "html.parser")

    jsonld: list[dict] = []
    for tag in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            _flatten_jsonld(json.loads(tag.string or tag.get_text() or ""), jsonld)
        except (ValueError, TypeError):
            continue

    meta: dict[str, str] = {}
    for m in soup.find_all("meta"):
        key = (m.get("name") or m.get("property") or "").strip().lower()
        if key and m.get("content") is not None:
            meta[key] = m.get("content", "")

    visible = copy.copy(soup)
    for t in visible.find_all(["head", "title", "script", "style", "noscript", "template"]):
        t.decompose()
    text, pii_count = redact(_clean(visible.get_text(" ", strip=True)))

    headings: list[tuple[int, str]] = []
    for h in soup.find_all(re.compile(r"^h[1-6]$")):
        headings.append((int(h.name[1]), redact(_clean(h.get_text(" ")))[0]))

    paragraphs = []
    for p in soup.find_all("p"):
        txt = _clean(p.get_text(" "))
        if txt:
            paragraphs.append(redact(txt)[0])

    links = []
    for a in soup.find_all("a", href=True):
        href = urljoin(fr.url, a["href"].strip())
        if href.startswith(("http://", "https://")):
            links.append((href, _clean(a.get_text(" "))))

    images = [(img.get("src", ""), (img.get("alt") or "").strip()) for img in soup.find_all("img")]

    title = redact(_clean(soup.title.get_text()))[0] if soup.title else ""
    html_tag = soup.find("html")
    return PageContext(
        url=fr.url,
        html=html,
        soup=soup,
        text=text,
        title=title,
        meta_description=redact(_clean(meta.get("description", "")))[0],
        html_lang=(html_tag.get("lang", "") if html_tag else "").strip(),
        h1s=[t for lvl, t in headings if lvl == 1],
        headings=headings,
        paragraphs=paragraphs,
        links=links,
        images=images,
        jsonld=jsonld,
        meta=meta,
        pii_redactions=pii_count,
        **common,
    )
