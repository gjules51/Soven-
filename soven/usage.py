"""
SOVEN usage tracking: what each run actually spent.

Every Claude call (scripts, research, web search, learning summaries)
records its model and token counts, and the learning review records its
API calls, so costs are measured instead of estimated.

    stats/usage/<workflow>-<YYYY-MM>.jsonl   one line per Claude call

The file name carries the workflow (GITHUB_WORKFLOW) so two workflows
running at once never write the same file. Recording never raises: a
failure to log must not stop a video.

    python -m soven.usage            # this month's totals
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FOLDER = PROJECT_ROOT / "stats" / "usage"

# USD per million tokens (input, output, cache read), from the Anthropic
# pricing page (platform.claude.com/docs/en/about-claude/pricing), 2026-12-17.
CLAUDE_PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-fable-5-2": (8.0, 40.0, 0.20),
}
WEB_SEARCH_PRICE = 10.0 / 1000  # per search

# Calls made during this process, for the run log: {service: count}.
_calls: dict = {}
_claude: list = []


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "local").lower()).strip("-") or "local"


def usage_file(now=None, folder=None) -> Path:
    now = now or datetime.now(timezone.utc)
    return Path(folder or FOLDER) / f"{_slug(os.getenv('GITHUB_WORKFLOW'))}-{now:%Y-%m}.jsonl"


def count(service: str, n: int = 1) -> None:
    """Count an API call (buffer, youtube_data_units, youtube_analytics, ...)."""

    _calls[service] = _calls.get(service, 0) + n


def calls() -> dict:
    return dict(_calls)


def claude_calls() -> list:
    return list(_claude)


def reset() -> None:
    _calls.clear()
    _claude.clear()


def claude_cost(model: str, input_tokens: int, output_tokens: int,
                cache_read: int = 0, searches: int = 0) -> float | None:
    price = CLAUDE_PRICES.get(model)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]
                  + cache_read * price[2]) / 1e6 + searches * WEB_SEARCH_PRICE, 6)


def record_claude(response, purpose: str = "", folder=None) -> None:
    """Log one Claude response's token use. Never raises."""

    try:
        use = getattr(response, "usage", None)
        if use is None:
            return
        model = str(getattr(response, "model", "") or "")
        server = getattr(use, "server_tool_use", None)
        row = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "purpose": purpose,
            "model": model,
            "input_tokens": int(getattr(use, "input_tokens", 0) or 0),
            "output_tokens": int(getattr(use, "output_tokens", 0) or 0),
            "cache_read": int(getattr(use, "cache_read_input_tokens", 0) or 0),
            "cache_write": int(getattr(use, "cache_creation_input_tokens", 0) or 0),
            "web_searches": int(getattr(server, "web_search_requests", 0) or 0) if server else 0,
        }
        row["cost_usd"] = claude_cost(model, row["input_tokens"] + row["cache_write"],
                                      row["output_tokens"], row["cache_read"],
                                      row["web_searches"])
        _claude.append(row)
        count("claude")
        path = usage_file(folder=folder)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
    except Exception:
        pass


def totals(folder=None, month: str | None = None) -> dict:
    month = month or f"{datetime.now(timezone.utc):%Y-%m}"
    out = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "web_searches": 0,
           "cost_usd": 0.0, "by_purpose": {}}
    for path in sorted(Path(folder or FOLDER).glob(f"*-{month}.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            out["calls"] += 1
            for key in ("input_tokens", "output_tokens", "web_searches"):
                out[key] += row.get(key) or 0
            out["cost_usd"] += row.get("cost_usd") or 0
            purpose = row.get("purpose") or "other"
            out["by_purpose"][purpose] = round(out["by_purpose"].get(purpose, 0)
                                               + (row.get("cost_usd") or 0), 4)
    out["cost_usd"] = round(out["cost_usd"], 4)
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    print(json.dumps(totals(month=argv[0] if argv else None), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
