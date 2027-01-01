"""The only paid Claude path in a research run, with a hard spending limit.

Before every call the most it could cost is reserved against the limit; if
that does not fit, the call is not made and the run stops spending. Actual
cost is then counted from the response's own token usage.

A plain completion has a true upper bound (counted input, capped output).
A web search call does not: search results are billed as input and the API
cannot cap them, so its reserve is set far above what such calls cost, and
if one ever exceeds its reserve no further calls are made.
"""

from soven import usage
from soven.market.limits import BudgetExceeded, SourceError

SEARCH_MODEL = "claude-haiku-5-5"
READ_MODEL = "claude-sonnet-5-5"
SEARCH_RESERVE = 0.20          # 2 searches plus up to ~200k result tokens
SEARCH_USD = 0.01
PRICES = {SEARCH_MODEL: (0.10, 0.50), READ_MODEL: (2.0, 10.0)}   # USD per million
HAIKU_LONG = (0.50, 2.50)      # Haiku prompts over 100,000 tokens


def _num(obj, name) -> int:
    return int(getattr(obj, name, 0) or 0)


class MeteredClaude:

    def __init__(self, client=None, limit_usd: float = 2.0, budget=None):
        self._client = client
        self.budget = budget
        if budget:
            limit_usd = min(limit_usd, budget.limits.max_usd_per_day - budget.today()[1])
        self.limit = max(0.0, limit_usd)
        self.spent = 0.0
        self.stopped = ""
        self.calls = []

    @property
    def client(self):
        if self._client is None:
            from anthropic import Anthropic
            from soven.settings import settings
            if not settings.ANTHROPIC_API_KEY:
                raise SourceError("ANTHROPIC_API_KEY is not set")
            # no automatic retries: a retried call could be billed twice
            self._client = Anthropic(api_key=settings.ANTHROPIC_API_KEY,
                                     timeout=180.0, max_retries=0)
        return self._client

    def _charge(self, purpose, usd) -> None:
        self.spent += usd
        self.calls.append({"purpose": purpose, "usd": round(usd, 6)})
        if self.budget:
            self.budget.record(purpose, usd)

    def _call(self, purpose, reserve, **request):
        if not self.stopped and self.spent + reserve > self.limit:
            self.stopped = (f"spending limit: ${self.spent:.3f} used of ${self.limit:.2f}, "
                            f"next call could cost ${reserve:.3f}")
        if self.stopped:
            raise BudgetExceeded(self.stopped)
        try:
            response = self.client.messages.create(**request)
        except Exception as error:
            status = getattr(error, "status_code", None)
            if not (status and 400 <= status < 500):
                self._charge(purpose, reserve)        # may have been billed
            raise SourceError(f"Claude call failed: {str(error)[:160]}") from error
        usage.record_claude(response, purpose=purpose)
        cost = self.cost(request["model"], response.usage)
        self._charge(purpose, cost)
        if cost > reserve:
            self.stopped = f"a {purpose} call cost ${cost:.3f}, above its ${reserve:.3f} reserve"
        return response

    @staticmethod
    def cost(model, use) -> float:
        fresh = _num(use, "input_tokens") + 1.25 * _num(use, "cache_creation_input_tokens")
        cached = _num(use, "cache_read_input_tokens")
        price = PRICES[model]
        if model == SEARCH_MODEL and fresh + cached > 100_000:
            price = HAIKU_LONG
        searches = _num(getattr(use, "server_tool_use", None), "web_search_requests")
        return ((fresh + 0.1 * cached) * price[0]
                + _num(use, "output_tokens") * price[1]) / 1e6 + searches * SEARCH_USD

    def search(self, question: str) -> list:
        """(url, title) pairs that a Claude web search returned."""

        response = self._call(
            "market_search", SEARCH_RESERVE, model=SEARCH_MODEL, max_tokens=1500,
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}],
            messages=[{"role": "user", "content": question}])
        links, problems = {}, []
        for block in response.content:
            if getattr(block, "type", "") != "web_search_tool_result":
                continue
            content = getattr(block, "content", None)
            if not isinstance(content, list):
                problems.append(str(getattr(content, "error_code", "unknown error")))
                continue
            for hit in content:
                url = getattr(hit, "url", "")
                if url:
                    links.setdefault(url, getattr(hit, "title", "") or "")
        if not links:
            raise SourceError("web search returned no links " + " ".join(problems))
        return list(links.items())

    def complete(self, prompt: str, max_tokens: int = 6000) -> str:
        messages = [{"role": "user", "content": prompt}]
        try:
            counted = self.client.messages.count_tokens(
                model=READ_MODEL, messages=messages).input_tokens
        except SourceError:
            raise
        except Exception as error:
            raise SourceError(f"token count failed: {str(error)[:160]}") from error
        inp, out = PRICES[READ_MODEL]
        response = self._call(
            "market_extraction", (counted * inp + max_tokens * out) / 1e6,
            model=READ_MODEL, max_tokens=max_tokens, messages=messages)
        return "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
