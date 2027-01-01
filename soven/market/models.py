"""Normalized data models. Every observation keeps its provenance."""

import hashlib
import math
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone

SALES_METRICS = ("units_sold", "sales_revenue")
DEMAND_METRICS = ("search_volume", "search_interest")   # never sales
MARKETPLACE_METRICS = ("sales_rank", "sell_through_rate", "rating", "review_count")
COMPETITION_METRICS = ("competitor_listing_count", "seller_count")
PRICE_METRICS = ("price",)
SOLD_PRICE_METRICS = ("avg_sold_price",)    # what buyers paid, not an asking price
# availability: 1 in stock, 0 not. purchase_indicator: a marketplace's own
# "N+ bought" badge, a rounded floor that is never counted as sold units.
OFFER_METRICS = ("availability", "purchase_indicator")
METRICS = (SALES_METRICS + DEMAND_METRICS + MARKETPLACE_METRICS
           + COMPETITION_METRICS + PRICE_METRICS + SOLD_PRICE_METRICS + OFFER_METRICS)
MONEY_METRICS = ("sales_revenue", "price", "avg_sold_price")

STATUSES = ("verified", "estimated", "inferred")
FRESH_DAYS, AGING_DAYS = 30, 90


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_day(text: str) -> date:
    return date.fromisoformat(str(text).strip()[:10])


def _digest(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


@dataclass
class Category:
    name: str
    aliases: list = field(default_factory=list)


@dataclass
class Product:
    key: str
    name: str
    category: str = ""
    aliases: list = field(default_factory=list)
    identifiers: dict = field(default_factory=dict)   # gtin, asin, ebay_epid
    description: str = ""
    mentions: list = field(default_factory=list)      # where it was discovered
    product_type: str = ""       # generic type, used to group near-identical items
    brand: str = ""              # as written in the name
    own_category: str = ""       # the model's reading of the item, checked against `category`

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Observation:
    product_key: str
    source: str
    metric: str
    value: float
    status: str               # verified, estimated or inferred
    market: str               # geographic market, e.g. "US"
    period_start: str         # the period measured (ISO dates)
    period_end: str
    collected_at: str         # when it was collected (ISO time)
    source_ref: str           # URL or record identifier
    unit: str = ""            # currency code for money, otherwise free text
    listing_id: str = ""
    seller: str = ""
    origin: str = ""          # where the figure first came from, if not `source`

    def __post_init__(self):
        for name in ("product_key", "source", "source_ref", "market", "collected_at"):
            if not str(getattr(self, name) or "").strip():
                raise ValueError(f"{name} is required")
        if self.metric not in METRICS:
            raise ValueError(f"unknown metric: {self.metric!r}")
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}, not {self.status!r}")
        if isinstance(self.value, bool):
            raise ValueError("value must be a number")
        self.value = float(self.value)
        if not math.isfinite(self.value) or self.value < 0:
            raise ValueError("value must be a finite number of zero or more")
        if self.metric == "availability" and self.value not in (0, 1):
            raise ValueError("availability is 1 (in stock) or 0")
        if self.metric == "sales_rank" and self.value < 1:
            raise ValueError("sales_rank starts at 1")
        if self.metric == "rating" and self.value > 5:
            raise ValueError("rating must be on a 5-point scale")
        if self.metric == "sell_through_rate" and self.value > 10_000:
            raise ValueError("sell_through_rate is a percentage")
        self.unit = str(self.unit or "").strip()
        if self.metric in MONEY_METRICS:
            self.unit = self.unit.upper()
            if len(self.unit) != 3:
                raise ValueError(f"{self.metric} needs a currency code in unit")
        self.market = self.market.strip().upper()
        if parse_day(self.period_end) < parse_day(self.period_start):
            raise ValueError("period_end is before period_start")
        datetime.fromisoformat(self.collected_at.replace("Z", "+00:00"))

    @property
    def period_days(self) -> int:
        return (parse_day(self.period_end) - parse_day(self.period_start)).days + 1

    def age_days(self, today: date | None = None) -> int:
        return max(0, ((today or now_utc().date()) - parse_day(self.period_end)).days)

    def freshness(self, today: date | None = None) -> str:
        age = self.age_days(today)
        return "fresh" if age <= FRESH_DAYS else "aging" if age <= AGING_DAYS else "stale"

    @property
    def id(self) -> str:
        """The same measurement collected twice has the same id."""

        return _digest(self.product_key, self.source, self.metric, self.market,
                       self.period_start, self.period_end, self.listing_id,
                       self.seller, self.unit,
                       self.source_ref if self.metric == "search_interest" else "")

    def to_dict(self, today: date | None = None) -> dict:
        return {**asdict(self), "id": self.id, "freshness": self.freshness(today)}

    @classmethod
    def from_dict(cls, row: dict) -> "Observation":
        return cls(**{k: row[k] for k in cls.__dataclass_fields__ if k in row})


@dataclass
class CompetitorListing:
    product_key: str
    source: str
    listing_id: str
    seller: str
    price: float
    currency: str
    observed: str
    source_ref: str


@dataclass
class EvidenceConfidence:
    score: int
    level: str
    parts: dict = field(default_factory=dict)


@dataclass
class OpportunityScore:
    product_key: str
    market: str
    total: float
    components: dict
    status: str               # verified_sales, evidence_backed, unverified_discovery_candidate
    confidence: EvidenceConfidence
    missing: list = field(default_factory=list)
    risks: list = field(default_factory=list)
    low: float = 0.0          # score range if unmeasured items were worst / best
    high: float = 100.0
    completeness: int = 0     # share of the 100 points that had data
    strong: bool = False
    why: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ResearchSession:
    id: str
    query: str
    market: str
    started_at: str
    category: str = ""
    finished_at: str = ""
    status: str = "running"
    sources: dict = field(default_factory=dict)   # source -> what happened
    errors: list = field(default_factory=list)
    product_keys: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)
