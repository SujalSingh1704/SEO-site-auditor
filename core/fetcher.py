"""Governed page fetcher: https only, SSRF guard on every hop, size cap, robots.txt."""
from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from typing import Protocol
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
import urllib3

from core.models import FetchResult

MAX_REDIRECTS = 5
AUX_MAX_BYTES = 500_000
REDIRECT_CODES = {301, 302, 303, 307, 308}


class FetchBlocked(Exception):
    def __init__(self, rule_id: str, detail: str):
        super().__init__(f"{rule_id}: {detail}")
        self.rule_id = rule_id
        self.detail = detail


class FetchError(Exception):
    """The page could not be fetched (network, HTTP error, too many redirects)."""


def _bad_ip(ip: ipaddress._BaseAddress) -> bool:
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified)


def _has_unsafe_chars(url: str) -> bool:
    return any(c.isspace() or c == chr(92) or ord(c) < 32 or ord(c) == 127 for c in url)


def check_url_policy(url: str, deny: list[str], resolve_dns: bool = True) -> tuple[bool, str, str]:
    if _has_unsafe_chars(url or ""):
        return False, "GOV-03", "URL contains spaces, backslashes or control characters"
    try:
        parsed = urlparse(url)
    except ValueError:
        return False, "GOV-03", "Not a valid URL"
    if parsed.scheme != "https" or not parsed.hostname:
        return False, "GOV-03", "Only full https:// URLs are allowed, e.g. https://example.com"
    if "@" in parsed.netloc:
        return False, "GOV-03", "URLs with credentials (user@host) are not allowed"
    host = parsed.hostname.lower().rstrip(".")
    # The host we check must be the host the HTTP client will connect to.
    try:
        client_host = (urllib3.util.parse_url(url).host or "").lower().strip("[]").rstrip(".")
    except Exception:  # noqa: BLE001
        return False, "GOV-03", "Not a valid URL"
    if client_host != host.strip("[]"):
        return False, "GOV-03", "Ambiguous URL: hosts disagree between parsers"
    for d in deny:
        d = d.lower()
        if host == d or host.endswith("." + d):
            return False, "GOV-04", f"Host '{host}' is on the deny list"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if _bad_ip(ip):
            return False, "GOV-04", f"Address {host} is private or reserved"
        return True, "GOV-04", "Public IP address"
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        except (socket.gaierror, UnicodeError, OSError):
            return False, "GOV-04", f"Host '{host}' could not be resolved"
        for info in infos:
            addr = info[4][0]
            try:
                if _bad_ip(ipaddress.ip_address(addr.split("%")[0])):
                    return False, "GOV-04", f"Host '{host}' resolves to private address {addr}"
            except ValueError:
                return False, "GOV-04", f"Host '{host}' resolved to an unexpected address"
    return True, "GOV-04", "Public host"


def robots_allows(robots_txt: str | None, user_agent: str, url: str) -> bool:
    if not robots_txt:
        return True
    rp = RobotFileParser()
    rp.parse(robots_txt.splitlines())
    return rp.can_fetch(user_agent, url)


def _sitemap_from_robots(robots_txt: str | None) -> str | None:
    for line in (robots_txt or "").splitlines():
        if line.lower().startswith("sitemap:"):
            return line.split(":", 1)[1].strip()
    return None


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


class Fetcher(Protocol):
    resolves_dns: bool

    def fetch(self, url: str, *, max_bytes: int, user_agent: str, deny: list[str]) -> FetchResult: ...


class LiveFetcher:
    resolves_dns = True

    def __init__(self, session: requests.Session | None = None, timeout: float = 15):
        self.session = session or requests.Session()
        self.timeout = timeout

    def _get(self, url: str, max_bytes: int, user_agent: str, deny: list[str]):
        """GET with manual redirects, policy re-check per hop and a streaming size cap."""
        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            ok, rule, detail = check_url_policy(current, deny, True)
            if not ok:
                raise FetchBlocked(rule, detail)
            try:
                resp = self.session.get(current, stream=True, allow_redirects=False,
                                        timeout=self.timeout,
                                        headers={"User-Agent": f"{user_agent}/1.0"})
            except requests.RequestException as e:
                raise FetchError(f"Could not connect: {type(e).__name__}") from e
            try:
                if resp.status_code in REDIRECT_CODES and resp.headers.get("Location"):
                    current = urljoin(current, resp.headers["Location"])
                    continue
                body = bytearray()
                for chunk in resp.iter_content(65536):
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise FetchBlocked("GOV-05", f"Response is larger than {max_bytes} bytes")
                ctype = resp.headers.get("Content-Type", "")
                enc = (resp.encoding if "charset" in ctype.lower() else None) or "utf-8"
                return current, resp.status_code, ctype, bytes(body).decode(enc, errors="replace")
            finally:
                resp.close()
        raise FetchError(f"Too many redirects (more than {MAX_REDIRECTS})")

    def _aux(self, url: str, user_agent: str, deny: list[str]) -> str | None:
        try:
            _u, status, _c, text = self._get(url, AUX_MAX_BYTES, user_agent, deny)
        except (FetchBlocked, FetchError):
            return None
        return text if status == 200 and text.strip() else None

    def fetch(self, url: str, *, max_bytes: int, user_agent: str, deny: list[str]) -> FetchResult:
        ok, rule, detail = check_url_policy(url, deny, True)
        if not ok:
            raise FetchBlocked(rule, detail)
        robots = self._aux(_origin(url) + "/robots.txt", user_agent, deny)
        if not robots_allows(robots, user_agent, url):
            raise FetchBlocked("GOV-06", f"robots.txt disallows {user_agent} for this page")
        final, status, ctype, html = self._get(url, max_bytes, user_agent, deny)
        if status >= 400:
            raise FetchError(f"The site answered HTTP {status}")
        origin = _origin(final)
        llms = self._aux(origin + "/llms.txt", user_agent, deny)
        sitemap = self._aux(_sitemap_from_robots(robots) or origin + "/sitemap.xml", user_agent, deny)
        return FetchResult(url=final, status=status, content_type=ctype, html=html,
                           robots_txt=robots, llms_txt=llms, sitemap_xml=sitemap,
                           size=len(html.encode("utf-8")))


class FixtureFetcher:
    """Serves bundled sites from disk: root/<host>/{index.html,robots.txt,llms.txt,sitemap.xml}."""

    resolves_dns = False

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _read(self, site: Path, name: str) -> str | None:
        f = site / name
        return f.read_text(encoding="utf-8") if f.is_file() else None

    def fetch(self, url: str, *, max_bytes: int, user_agent: str, deny: list[str]) -> FetchResult:
        ok, rule, detail = check_url_policy(url, deny, False)
        if not ok:
            raise FetchBlocked(rule, detail)
        host = (urlparse(url).hostname or "").lower()
        site = self.root / host
        if not (site / "index.html").is_file():
            raise FetchError(f"No bundled sample for host '{host}'")
        robots = self._read(site, "robots.txt")
        if not robots_allows(robots, user_agent, url):
            raise FetchBlocked("GOV-06", f"robots.txt disallows {user_agent} for this page")
        html = self._read(site, "index.html") or ""
        size = len(html.encode("utf-8"))
        if size > max_bytes:
            raise FetchBlocked("GOV-05", f"Response is larger than {max_bytes} bytes")
        return FetchResult(url=url, status=200, content_type="text/html; charset=utf-8", html=html,
                           robots_txt=robots, llms_txt=self._read(site, "llms.txt"),
                           sitemap_xml=self._read(site, "sitemap.xml"), size=size)
