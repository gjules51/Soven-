"""Request quotas, spending limits and retries for source adapters.

Costs are configured estimates, not provider invoices: set them to match
your plans. A limit that is reached stops the source with a clear error.
"""

import json
import os
import time
from dataclasses import dataclass

from soven.market.models import now_utc


class SourceError(RuntimeError):
    """A source could not answer. Never replaced with made-up data."""


class TransientSourceError(SourceError):
    """Worth retrying: timeout, rate limit or server error."""


class BudgetExceeded(SourceError):
    pass


@dataclass
class Limits:
    max_requests_per_run: int = 20
    max_requests_per_day: int = 100
    max_usd_per_day: float = 2.0

    @classmethod
    def from_env(cls) -> "Limits":
        return cls(int(os.getenv("SOVEN_MARKET_MAX_REQUESTS_PER_RUN") or 20),
                   int(os.getenv("SOVEN_MARKET_MAX_REQUESTS_PER_DAY") or 100),
                   float(os.getenv("SOVEN_MARKET_MAX_USD_PER_DAY") or 2.0))


class Budget:

    def __init__(self, path, limits: Limits | None = None):
        self.path = path
        self.limits = limits or Limits.from_env()
        self.run_requests = 0

    def today(self) -> tuple:
        day, count, cost = now_utc().date().isoformat(), 0, 0.0
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("day") == day:
                    count += 1
                    cost += row.get("usd", 0.0)
        return count, cost

    def start_run(self) -> None:
        self.run_requests = 0

    def record(self, source: str, usd: float) -> None:
        """Log money already spent (measured, not estimated)."""

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"day": now_utc().date().isoformat(),
                                     "source": source, "usd": usd}) + "\n")

    def spend(self, source: str, usd: float) -> None:
        count, cost = self.today()
        if self.run_requests >= self.limits.max_requests_per_run:
            raise BudgetExceeded(f"{source}: request limit for this run reached")
        if count >= self.limits.max_requests_per_day:
            raise BudgetExceeded(f"{source}: daily request limit reached")
        if cost + usd > self.limits.max_usd_per_day + 1e-9:
            raise BudgetExceeded(f"{source}: daily spending limit reached")
        self.run_requests += 1
        self.record(source, usd)


def with_retries(call, attempts: int = 3, sleep=time.sleep):
    """Run call(), retrying only transient failures with growing pauses."""

    for attempt in range(1, attempts + 1):
        try:
            return call()
        except TransientSourceError:
            if attempt == attempts:
                raise
            sleep(2 ** attempt)
