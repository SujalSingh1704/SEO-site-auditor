import socket

import pytest

import core.fetcher as fetcher_mod
from core.fetcher import (
    FetchBlocked,
    FetchError,
    FixtureFetcher,
    LiveFetcher,
    check_url_policy,
    robots_allows,
)

UA = "SearchVisibilityAuditor"
DENY = ["localhost", "127.0.0.1", "0.0.0.0", "169.254.169.254", "internal", "local"]


class FakeResp:
    def __init__(self, status=200, body=b"", headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self.encoding = "utf-8"

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        pass


class FakeSession:
    """Maps exact URLs to FakeResp; anything else is a 404."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        assert kw.get("allow_redirects") is False
        return self.routes.get(url, FakeResp(404, b"", {"Content-Type": "text/plain"}))


@pytest.fixture
def public_dns(monkeypatch):
    table = {"site.test": "93.184.216.34", "evil.test": "10.0.0.5", "other.test": "93.184.216.35"}

    def fake_getaddrinfo(host, *a, **k):
        if host not in table:
            raise socket.gaierror("no such host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (table[host], 443))]

    monkeypatch.setattr(fetcher_mod.socket, "getaddrinfo", fake_getaddrinfo)


def fetch(session, url="https://site.test/", max_bytes=1_500_000):
    return LiveFetcher(session=session).fetch(url, max_bytes=max_bytes, user_agent=UA, deny=DENY)


# ---------- URL policy ----------
def test_policy_blocks_http():
    ok, rule, _ = check_url_policy("http://a.com", [], False)
    assert (ok, rule) == (False, "GOV-03")


def test_policy_blocks_malformed():
    ok, rule, _ = check_url_policy("example.com", [], False)
    assert (ok, rule) == (False, "GOV-03")


@pytest.mark.parametrize("url", ["https://localhost/", "https://192.168.1.1/",
                                 "https://169.254.169.254/", "https://db.internal/"])
def test_policy_blocks_localhost_and_private_ip(url):
    ok, rule, _ = check_url_policy(url, DENY, False)
    assert (ok, rule) == (False, "GOV-04")


def test_policy_blocks_name_resolving_to_private(public_dns):
    ok, rule, _ = check_url_policy("https://evil.test/", DENY, True)
    assert (ok, rule) == (False, "GOV-04")


def test_policy_allows_public(public_dns):
    assert check_url_policy("https://site.test/", DENY, True)[0]


def test_robots_allows():
    assert robots_allows(None, UA, "https://x.test/")
    assert not robots_allows(f"User-agent: {UA}\nDisallow: /", UA, "https://x.test/a")


# ---------- LiveFetcher ----------
def test_live_fetch_ok(public_dns):
    s = FakeSession({
        "https://site.test/robots.txt": FakeResp(200, b"User-agent: *\nAllow: /\n", {"Content-Type": "text/plain"}),
        "https://site.test/": FakeResp(200, b"<html><h1>Hi</h1></html>"),
        "https://site.test/llms.txt": FakeResp(200, b"# Site", {"Content-Type": "text/plain"}),
    })
    fr = fetch(s)
    assert "<h1>Hi</h1>" in fr.html
    assert fr.status == 200 and fr.content_type.startswith("text/html")
    assert fr.llms_txt == "# Site"
    assert fr.sitemap_xml is None  # 404


def test_redirect_to_http_blocked(public_dns):
    s = FakeSession({
        "https://site.test/": FakeResp(301, b"", {"Location": "http://evil.test/"}),
    })
    with pytest.raises(FetchBlocked) as e:
        fetch(s)
    assert e.value.rule_id == "GOV-03"


def test_redirect_to_private_ip_blocked(public_dns):
    s = FakeSession({
        "https://site.test/": FakeResp(302, b"", {"Location": "https://evil.test/"}),
    })
    with pytest.raises(FetchBlocked) as e:
        fetch(s)
    assert e.value.rule_id == "GOV-04"


def test_redirect_to_public_followed(public_dns):
    s = FakeSession({
        "https://site.test/": FakeResp(301, b"", {"Location": "https://other.test/page"}),
        "https://other.test/page": FakeResp(200, b"<html>moved</html>"),
    })
    fr = fetch(s)
    assert fr.url == "https://other.test/page" and "moved" in fr.html


def test_too_many_redirects(public_dns):
    s = FakeSession({"https://site.test/": FakeResp(301, b"", {"Location": "https://site.test/"})})
    with pytest.raises(FetchError):
        fetch(s)


def test_size_cap(public_dns):
    s = FakeSession({"https://site.test/": FakeResp(200, b"x" * 2_000_000)})
    with pytest.raises(FetchBlocked) as e:
        fetch(s, max_bytes=1_500_000)
    assert e.value.rule_id == "GOV-05"


def test_robots_disallow(public_dns):
    s = FakeSession({
        "https://site.test/robots.txt": FakeResp(200, f"User-agent: {UA}\nDisallow: /".encode(), {"Content-Type": "text/plain"}),
        "https://site.test/": FakeResp(200, b"<html></html>"),
    })
    with pytest.raises(FetchBlocked) as e:
        fetch(s)
    assert e.value.rule_id == "GOV-06"
    assert "https://site.test/" not in s.calls  # page never fetched


def test_http_error_status_is_fetch_error(public_dns):
    s = FakeSession({"https://site.test/": FakeResp(500, b"oops")})
    with pytest.raises(FetchError):
        fetch(s)


# ---------- FixtureFetcher ----------
def test_fixture_fetcher_serves_sample():
    f = FixtureFetcher("samples")
    assert f.resolves_dns is False
    fr = f.fetch("https://sample.example/", max_bytes=1_500_000, user_agent=UA, deny=DENY)
    assert "<h1" in fr.html
    assert fr.robots_txt


def test_fixture_fetcher_unknown_host():
    with pytest.raises(FetchError):
        FixtureFetcher("samples").fetch("https://nope.example/", max_bytes=10**6, user_agent=UA, deny=DENY)


# ---------- final review fixes ----------
@pytest.mark.parametrize("url", ["https://127.0.0.1\@example.com/", "https://user@example.com/",
                                 "https://exa mple.com/", "https://example.com/\x00"])
def test_policy_rejects_parser_confusion(url):
    ok, rule, _ = check_url_policy(url, DENY, False)
    assert (ok, rule) == (False, "GOV-03")


def test_redirect_with_parser_confusion_blocked(public_dns):
    s = FakeSession({"https://site.test/": FakeResp(302, b"", {"Location": "https://127.0.0.1\@site.test/"})})
    with pytest.raises(FetchBlocked) as e:
        fetch(s)
    assert e.value.rule_id == "GOV-03"
