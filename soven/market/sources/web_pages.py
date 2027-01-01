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

from soven.market import quality
from soven.market.limits import BudgetExceeded, SourceError
from soven.market.sources.base import Document, SourceAdapter, SourceResult
from soven.web import USER_AGENT, html_to_text, web_off

NOT_READ = ("amazon.", "amzn.", "ebay.", "walmart.", "tiktok.", "aliexpress.", "temu.", "etsy.",
            "youtube.", "facebook.", "instagram.", "reddit.", "pinterest.")
AFFILIATE = re.compile(r"(earn|receive|get)s? (a |an )?(small )?(affiliate )?commission|"
                       r"affiliate (links?|commission|partner)|as an amazon associate", re.I)
# categories where affiliate roundups would otherwise fill the list
AFFILIATE_CAP = {"beauty": 2}
PAGES = {"home": 8, "electronics": 8, "automotive": 6, "beauty": 5, "hobbies": 5}
BLOCKED = re.compile(r"captcha|are you a (robot|human)|access denied|verify you are", re.I)
ANGLES = (
    "Find pages on US retailer sites listing current best-selling or top-rated {c}. "
    "Search, then reply with one short sentence.",
    "Find recent consumer reviews or buying guides that name specific {c} models by brand. "
    "Search, then reply with one short sentence.",
)
# a further search where earlier runs found nothing usable
EXTRA = {
    "home": "Find tested product reviews of specific models by brand and model name: robot "
            "and cordless vacuums, air fryers, coffee makers, cookware, air purifiers. "
            "Search, then reply with one short sentence.",
    "electronics": "Find tested product reviews of specific models by brand and model number: "
                   "headphones, earbuds, TVs, laptops, monitors, speakers, cameras. "
                   "Search, then reply with one short sentence.",
}
SEARCH_FOR = {
    "home": "kitchen, cleaning and home goods",
    "electronics": "consumer electronics",
    "beauty": "skincare, makeup and hair care products",
    "automotive": "car accessories and car care products (not vehicles)",
    "hobbies": "craft, game and hobby supplies",
}


def _not_read(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host.startswith(s) or f".{s}" in host for s in NOT_READ)


def _open(url: str, limit: int = 2_000_000) -> tuple:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=20) as response:
        if _not_read(response.geturl()):        # a short link can redirect there
            raise SourceError("redirected to a site not read by policy")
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
    if _not_read(url):
        return "", "site not read by policy"
    if quality.source_class(url) in ("encyclopedia", "seller_marketing"):
        return "", "encyclopedia or seller-marketing page"
    if _not_read(url):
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

    def __init__(self, claude=None, reader=read_page, pages_per_category: int = 0):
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
        extra = EXTRA.get(category.lower())
        for angle in ANGLES + ((extra,) if extra else ()):
            try:
                for url, title in self.claude.search(
                        angle.format(c=SEARCH_FOR.get(category.lower(), category))):
                    links.setdefault(url, title)
            except BudgetExceeded as error:
                result.errors.append(str(error))
                break
            except SourceError as error:
                result.errors.append(f"{category}: {error}")
        # retailers first, then marketplace data, then consumer publications
        order = quality.SOURCE_ORDER
        return sorted(((u, t) for u, t in links.items()
                       if quality.source_class(u) in order),
                      key=lambda item: order.index(quality.source_class(item[0])))

    def collect(self, query):
        result, seen, by_category = SourceResult(), set(), []
        for category in query.categories or [query.category or query.text]:
            documents, publishers, affiliates = [], set(), 0
            wanted = self.per_category or PAGES.get(category.lower(), 6)
            for url, title in self._links(category, result):
                if len(documents) >= wanted:
                    break
                site = quality.site(url)
                if url in seen or site in publishers:      # one page per publisher
                    continue
                seen.add(url)
                text, why = self.reader(url)
                affiliate = bool(text and (AFFILIATE.search(text)
                                          or quality.TEMPLATE_PATH in url))
                cap = AFFILIATE_CAP.get(category.lower())
                if affiliate and cap is not None and affiliates >= cap:
                    text, why = "", "affiliate roundup beyond this category's cap"
                affiliates += bool(text) and affiliate
                result.consulted.append({"url": url, "publisher": site, "category": category,
                                         "affiliate": affiliate, "outcome": why or "read"})
                if text:
                    publishers.add(site)
                    documents.append(Document(url, title, text, category))
            by_category.append(documents)
        # take categories in turn, so a spending stop does not starve the last ones
        result.documents = [d for group in zip_longest(*by_category) for d in group if d]
        if not result.documents:
            raise SourceError("no pages could be read: " + "; ".join(result.errors[:3]))
        return result
