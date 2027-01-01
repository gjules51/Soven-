"""Firecrawl web search and page extraction (v2 API, FIRECRAWL_API_KEY).

Access restrictions are respected: only Firecrawl's basic proxy is
requested (never the enhanced or stealth ones), sign-in and CAPTCHA pages are
dropped, and a refused page is reported, not retried another way. Pages are
used to discover product names; no sales or price figure is read from them.
"""

import json
import os
import re
import urllib.error
import urllib.request

from soven.market.limits import SourceError, TransientSourceError, with_retries
from soven.market.sources.base import Document, SourceAdapter, SourceResult

BASE = "https://api.firecrawl.dev/v2"
BLOCKED = re.compile(r"captcha|are you a robot|verify (that )?you are (a )?human|access denied",
                     re.IGNORECASE)


def http_post(url: str, body: dict, key: str, timeout: int = 60) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        kind = TransientSourceError if error.code in (408, 429) or error.code >= 500 else SourceError
        raise kind(f"Firecrawl HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise TransientSourceError(f"Firecrawl unreachable: {error}") from error
    except ValueError as error:
        raise SourceError("Firecrawl returned unreadable data") from error


class FirecrawlAdapter(SourceAdapter):
    name = "firecrawl"
    access = "api"
    paid = True

    def __init__(self, key=None, post=http_post, budget=None, sleep=None, cost=None):
        self.key = key if key is not None else os.getenv("FIRECRAWL_API_KEY", "")
        self.post = post
        self.budget = budget
        self.sleep = sleep
        self.cost = float(cost if cost is not None
                          else os.getenv("SOVEN_MARKET_FIRECRAWL_USD_PER_REQUEST") or 0.01)

    def status(self):
        return (True, "API key set") if self.key else (False, "set FIRECRAWL_API_KEY")

    def _call(self, path, body):
        def once():
            if self.budget:
                self.budget.spend(self.name, self.cost)
            return self.post(f"{BASE}/{path}", body, self.key)

        return with_retries(once, **({"sleep": self.sleep} if self.sleep else {}))

    def collect(self, query):
        if not self.key:
            raise SourceError("FIRECRAWL_API_KEY is not set")
        reply = self._call("search", {"query": query.text, "limit": query.limit,
                                      "country": query.market})
        if not reply.get("success", True):
            raise SourceError("Firecrawl search failed")
        data = reply.get("data") or {}
        hits = data.get("web", []) if isinstance(data, dict) else data
        result = SourceResult()
        for hit in hits[:query.limit]:
            url = hit.get("url", "")
            if not url.startswith(("http://", "https://")):
                continue
            try:
                page = self._call("scrape", {"url": url, "formats": ["markdown"],
                                             "onlyMainContent": True, "proxy": "basic"})
            except SourceError as error:
                result.errors.append(f"{url}: {error}")
                continue
            content = page.get("data") or {}
            text = content.get("markdown") or ""
            code = (content.get("metadata") or {}).get("statusCode", 200)
            if code >= 400 or (len(text) < 2000 and BLOCKED.search(text)):
                result.errors.append(f"{url}: page is restricted, skipped")
                continue
            if text:
                result.documents.append(Document(url, hit.get("title", ""), text[:8000]))
        return result
