"""
SOVEN web research: lets agents look things up on the live web.

Every lookup tries several routes and uses the first that works, so one
outage never leaves an agent blind:

    search(question)
        1. Claude with Anthropic's web search tool (ANTHROPIC_API_KEY,
           already set): searches, reads the pages and answers with the
           links it used
        2. Wikipedia search (no key needed): the best-matching articles'
           opening paragraphs
    fetch(url)            one page as plain text
    wikipedia(title)      an article's body (no references or lists)
    wikiquote(title)      a person's quotes, without the disputed and
                          misattributed sections, so a quote taken from it
                          can be checked word for word

Each result says which route answered (Finding.route) and what failed on
the way (Finding.tried), so the journal shows when a workaround was used.

Settings (environment variables):
    SOVEN_WEB_SEARCH_TOOL   the Anthropic web search tool version,
                            default "web_search_20250305"
    SOVEN_WEB_SEARCH_MODEL  the Claude model for searching, default the
                            provider's default model
    SOVEN_WEB_SEARCH_USES   searches Claude may run per question, default 5
    SOVEN_WEB_OFF=1         no web lookups at all (tests, offline runs)
"""

import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

USER_AGENT = "soven-research/0.2 (https://github.com/gjules51/Soven-)"
MAX_PAGE_CHARS = 8000
MAX_SOURCE_CHARS = 6000

MOCK_MARKERS = ("[MOCK AI RESPONSE]", "[BACKUP RESPONSE]")

WIKI_END = re.compile(r"\n==\s*(See also|References|Notes|Further reading|External links|"
                      r"Sources|Bibliography|Works cited|Citations)\s*==", re.IGNORECASE)
# Wikiquote sections that are NOT the person's own reliable words.
QUOTE_END = re.compile(r"\n==\s*(Disputed|Misattributed|Quotes about|Quotations about|"
                       r"About [^=]+|See also|External links|Sources)\s*==", re.IGNORECASE)


def is_real(text) -> bool:
    """A real model answer, not a test provider's placeholder."""

    return bool(text and str(text).strip()) and not any(m in str(text) for m in MOCK_MARKERS)


def web_off() -> bool:
    return (os.getenv("SOVEN_WEB_OFF") or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Finding:
    question: str
    text: str = ""
    links: list = field(default_factory=list)
    route: str = ""                               # which route answered
    tried: list = field(default_factory=list)     # routes that failed, with why

    @property
    def ok(self) -> bool:
        return bool(self.text.strip())

    def note(self, limit=2500) -> str:
        """For a prompt: the answer and where it came from."""

        if not self.ok:
            return ""
        links = "".join(f"\n- {link}" for link in self.links[:8])
        return f"{self.text.strip()[:limit]}" + (f"\nSources:{links}" if links else "")


# ---------- plain HTTP ----------

def get_json(url: str, timeout=20) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def get_text(url: str, timeout=20) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(2_000_000)
        charset = response.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, errors="replace")


def html_to_text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</p>|</h[1-6]>|</li>", "\n", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    page = html.unescape(page)
    lines = [" ".join(line.split()) for line in page.splitlines()]
    return "\n".join(line for line in lines if line)


def _wiki_extract(host: str, title: str, fetch_json=get_json) -> str:
    url = (f"https://{host}/w/api.php?action=query&prop=extracts&explaintext=1"
           f"&redirects=1&format=json&titles=" + urllib.parse.quote(title))
    pages = (fetch_json(url).get("query") or {}).get("pages") or {}
    page = next(iter(pages.values()), {})
    if "missing" in page:
        return ""
    return page.get("extract") or ""


def wikipedia(title: str, fetch_json=get_json, limit=MAX_SOURCE_CHARS) -> str:
    text = WIKI_END.split(_wiki_extract("en.wikipedia.org", title, fetch_json))[0]
    return text.strip()[:limit]


def wikiquote(title: str, fetch_json=get_json, limit=MAX_SOURCE_CHARS) -> str:
    """The person's or work's own quotes; disputed, misattributed and
    'quotes about' sections are cut off."""

    text = QUOTE_END.split(_wiki_extract("en.wikiquote.org", title, fetch_json))[0]
    return text.strip()[:limit]


def wikipedia_search(question: str, fetch_json=get_json, results=3) -> Finding:
    finding = Finding(question, route="wikipedia")
    url = ("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json"
           f"&srlimit={results}&srsearch=" + urllib.parse.quote(question))
    hits = ((fetch_json(url).get("query") or {}).get("search") or [])
    parts = []
    for hit in hits:
        title = hit.get("title", "")
        text = wikipedia(title, fetch_json, limit=1200)
        if text:
            parts.append(f"{title}: {text}")
            finding.links.append("https://en.wikipedia.org/wiki/"
                                 + urllib.parse.quote(title.replace(" ", "_")))
    finding.text = "\n\n".join(parts)
    return finding


# ---------- Claude with web search ----------

class ClaudeWebSearch:
    """Claude answers a question after searching the web itself."""

    def __init__(self, client=None, model=None, uses=None, tool=None):
        self._client = client
        self.model = model or os.getenv("SOVEN_WEB_SEARCH_MODEL") or ""
        self.uses = int(uses or os.getenv("SOVEN_WEB_SEARCH_USES") or 5)
        self.tool = tool or os.getenv("SOVEN_WEB_SEARCH_TOOL") or "web_search_20250305"

    @property
    def client(self):
        if self._client is None:
            from anthropic import Anthropic
            from soven.settings import settings
            if not settings.ANTHROPIC_API_KEY:
                raise RuntimeError("ANTHROPIC_API_KEY is not set")
            self._client = Anthropic(api_key=settings.ANTHROPIC_API_KEY,
                                     timeout=180.0, max_retries=2)
        return self._client

    def ask(self, question: str, max_tokens=4000) -> Finding:
        if not self.model:
            from soven.anthropic_provider import DEFAULT_CLAUDE_MODEL
            self.model = DEFAULT_CLAUDE_MODEL
        response = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            tools=[{"type": self.tool, "name": "web_search", "max_uses": self.uses}],
            messages=[{"role": "user", "content": question}],
        )
        from soven import usage
        usage.record_claude(response, purpose="web_search")
        texts, links = [], []
        for block in response.content:
            kind = getattr(block, "type", "")
            if kind == "text":
                texts.append(block.text)
                for cite in getattr(block, "citations", None) or []:
                    url = getattr(cite, "url", "")
                    if url and url not in links:
                        links.append(url)
            elif kind == "web_search_tool_result":
                for result in getattr(block, "content", None) or []:
                    url = getattr(result, "url", "")
                    if url and url not in links:
                        links.append(url)
        text = "".join(texts).strip()
        if not is_real(text):
            raise RuntimeError("web search returned no usable answer")
        return Finding(question, text, links, route="claude-web-search")


# ---------- the researcher agents use ----------

class WebResearcher:
    """search() tries Claude's web search, then Wikipedia; never raises."""

    def __init__(self, claude=None, fetch_json=get_json, fetch_text=get_text):
        self.claude = claude if claude is not None else ClaudeWebSearch()
        self.fetch_json = fetch_json
        self.fetch_text = fetch_text

    def search(self, question: str) -> Finding:
        tried = []
        if web_off():
            return Finding(question, tried=["web lookups are off (SOVEN_WEB_OFF)"])
        if self.claude:
            try:
                finding = self.claude.ask(question)
                finding.tried = tried
                return finding
            except Exception as error:
                tried.append(f"claude-web-search: {str(error)[:160]}")
        try:
            finding = wikipedia_search(question, self.fetch_json)
            if finding.ok:
                finding.tried = tried
                return finding
            tried.append("wikipedia: no matching articles")
        except Exception as error:
            tried.append(f"wikipedia: {str(error)[:160]}")
        return Finding(question, tried=tried)

    def fetch(self, url: str, limit=MAX_PAGE_CHARS) -> str:
        if web_off():
            return ""
        return html_to_text(self.fetch_text(url))[:limit]

    def wikipedia(self, title: str, limit=MAX_SOURCE_CHARS) -> str:
        return "" if web_off() else wikipedia(title, self.fetch_json, limit)

    def wikiquote(self, title: str, limit=MAX_SOURCE_CHARS) -> str:
        return "" if web_off() else wikiquote(title, self.fetch_json, limit)


def register(registry, researcher=None) -> None:
    """Make the web tools available through SOVEN's ToolRegistry."""

    researcher = researcher or WebResearcher()
    tools = {
        "web_search": ("Search the live web and answer with sources.",
                       lambda question: researcher.search(question).__dict__),
        "web_fetch": ("Read one web page as plain text.", researcher.fetch),
        "wikipedia": ("Read an English Wikipedia article.", researcher.wikipedia),
        "wikiquote": ("Read a person's verified quotes from Wikiquote.", researcher.wikiquote),
    }
    for name, (description, handler) in tools.items():
        if name not in registry.list_tools():
            registry.register_tool(name, description, "research", handler)
