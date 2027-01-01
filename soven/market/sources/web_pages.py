"""Discovery from public web pages: Claude's web search finds links, then
each page is read on its own, so every product is cited to the page that
named it.

Marketplace sites are not read (their terms restrict automated access),
robots.txt is honoured, and a page that asks for a CAPTCHA or refuses
access is skipped.
"""

import re
import urllib.error
import urllib.request
from itertools import zip_longest
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from soven.market.limits import BudgetExceeded, SourceError
from soven.market.sources.base import Document, SourceAdapter, SourceResult
from soven.web import USER_AGENT, html_to_text, web_off

NOT_READ = ("amazon.", "ebay.", "walmart.", "tiktok.", "aliexpress.", "temu.", "etsy.",
            "youtube.", "facebook.", "instagram.", "reddit.", "pinterest.")
BLOCKED = re.compile(r"captcha|are you a (robot|human)|access denied|verify you are", re.I)
ANGLES = (
    "Find recent articles listing the best-selling {c} products US shoppers are buying. "
    "Search, then reply with one short sentence.",
    "Find recent retailer or trade reports on trending and fast-selling {c} consumer "
    "products in the US. Search, then reply with one short sentence.",
)


def publisher(url: str) -> str:
    """The site that published a page, ignoring subdomains."""

    parts = (urlsplit(url).hostname or "").lower().split(".")
    keep = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("co", "com") else 2
    return ".".join(parts[-keep:])


def _open(url: str, limit: int = 2_000_000) -> tuple:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=20) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return (response.headers.get_content_type(),
                response.read(limit).decode(charset, errors="replace"))


def robots_allows(url: str, open_url=_open) -> bool:
    parts = urlsplit(url)
    rules = RobotFileParser()
    try:
        _, text = open_url(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except urllib.error.HTTPError as error:
        return error.code in (404, 410)
    except Exception:
        return False
    rules.parse(text.splitlines())
    return rules.can_fetch(USER_AGENT, url)


def read_page(url: str, open_url=_open) -> tuple:
    """(text, "") or ("", why it was not read)."""

    host = (urlsplit(url).hostname or "").lower()
    if urlsplit(url).scheme not in ("http", "https") or "." not in host \
            or host.replace(".", "").isdigit():
        return "", "not a public web address"
    if any(host.startswith(s) or f".{s}" in host for s in NOT_READ):
        return "", "site not read by policy"
    if not robots_allows(url, open_url):
        return "", "robots.txt does not allow it"
    try:
        kind, body = open_url(url)
    except Exception as error:
        return "", f"could not be fetched ({str(error)[:60]})"
    if "html" not in kind:
        return "", "not a web page"
    text = html_to_text(body)[:20_000]
    if len(text) < 600 or BLOCKED.search(text[:1500]):
        return "", "blocked or no readable text"
    return text, ""


class WebPagesAdapter(SourceAdapter):
    name = "web_pages"
    access = "web"
    paid = True

    def __init__(self, claude=None, reader=read_page, pages_per_category: int = 6):
        self.claude = claude
        self.reader = reader
        self.per_category = pages_per_category

    def status(self):
        if web_off():
            return False, "web lookups are off (SOVEN_WEB_OFF)"
        if self.claude is None:
            return False, "needs an approved, metered Claude run (--approve-paid)"
        return True, "Claude web search, then public pages"

    def _links(self, category, result) -> list:
        links = {}
        for angle in ANGLES:
            try:
                for url, title in self.claude.search(angle.format(c=category)):
                    links.setdefault(url, title)
            except BudgetExceeded as error:
                result.errors.append(str(error))
                break
            except SourceError as error:
                result.errors.append(f"{category}: {error}")
        return list(links.items())

    def collect(self, query):
        result, seen, by_category = SourceResult(), set(), []
        for category in query.categories or [query.category or query.text]:
            documents, publishers = [], set()
            for url, title in self._links(category, result):
                if len(documents) >= self.per_category:
                    break
                site = publisher(url)
                if url in seen or site in publishers:      # one page per publisher
                    continue
                seen.add(url)
                text, why = self.reader(url)
                result.consulted.append({"url": url, "publisher": site,
                                         "category": category, "outcome": why or "read"})
                if text:
                    publishers.add(site)
                    documents.append(Document(url, title, text, category))
            by_category.append(documents)
        # take categories in turn, so a spending stop does not starve the last ones
        result.documents = [d for group in zip_longest(*by_category) for d in group if d]
        if not result.documents:
            raise SourceError("no pages could be read: " + "; ".join(result.errors[:3]))
        return result
