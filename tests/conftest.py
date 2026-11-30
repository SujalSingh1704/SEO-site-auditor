import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.models import FetchResult  # noqa: E402
from core.page import build_context  # noqa: E402


def make_ctx(html: str, url="https://site.test/", robots=None, llms=None, sitemap=None,
             content_type="text/html"):
    fr = FetchResult(url=url, status=200, content_type=content_type, html=html,
                     robots_txt=robots, llms_txt=llms, sitemap_xml=sitemap,
                     size=len(html.encode("utf-8")))
    return build_context(fr)
