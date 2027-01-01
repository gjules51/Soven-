# Market Intelligence department

Finds and scores products people are buying, in any industry. It researches
and reports only: it never buys, lists or publishes anything.

## Use

    python -m soven.market sources        # what is connected
    python -m soven.market research "kitchen storage"                  # free: your imports only
    python -m soven.market research "kitchen storage" --approve-paid   # adds web research
    python -m soven.market research "consumer products" --approve-paid \
        --categories home,electronics,beauty,automotive,hobbies --limit-usd 2
    python -m soven.market weekly         # rescore stored history, free
    python -m soven.market tracked

Results go to `data/market/` (ignored by git). `SOVEN_MARKET_DIR` changes it.
Figures from exports or paid providers, and any score or report built on them,
go to `data/market-private/` instead and are never committed. Keys belong in
environment variables or repository secrets.

## Flow

Product Discovery -> Sales Data -> Trend Analysis -> Competitor Research ->
Research Analyst, each passed on with the orchestrator's `handoff`. Sources run
through the tool registry, so each use is permission-checked and audited.

## Data sources

| Source | How it connects | Needs |
|---|---|---|
| Firecrawl | API, discovery only | `FIRECRAWL_API_KEY`, `--approve-paid` |
| Web pages | Claude web search for links, then each public page is read; discovery only | `--approve-paid` |
| Google Trends | CSV you fill in | your own export |
| Amazon Product Opportunity Explorer | CSV you fill in | seller account with access |
| eBay Product Research | CSV you fill in | seller account |
| Google Merchant Center Market Insights | CSV you fill in | eligible account |
| TikTok Shop Analytics | CSV you fill in | seller account |
| Other public research | CSV you fill in | a URL per figure |

Imports: `data/market/imports/<source>*.csv` with the columns from
`python -m soven.market template`, where source is `google_trends`,
`amazon_poe`, `ebay_research`, `merchant_center`, `tiktok_shop` or
`public_research`. `status` is `verified`, `estimated` or `inferred`. For
Google Trends, give every row from one export the same `source_ref`.

## Score

Three separate numbers:

- **Opportunity:** points earned out of the points that could be measured, with
  the range if missing items turned out worst or best. Unverified: at most 50.
- **Evidence confidence:** how independent, direct and recent the evidence is.
- **Data completeness:** share of the 100 points that had data.

Weights: sales 30, demand growth 20, marketplace performance 15, cross-source
15, competition 10, consistency 10. "Strong" needs two independent origins,
including sales or a sales estimate. Publications naming a product give at most
10 points and never count as sales. Products are grouped by a generic type that
the model assigns; that label is a classification, not a measured fact.

## Limits on spending

`--limit-usd` (default 2) is a hard ceiling for a run's Claude calls: each call
reserves its worst-case cost first and is not made if that would not fit. The
reserve for a web search call is an allowance, because search result size is not
capped by the API. `SOVEN_MARKET_MAX_USD_PER_DAY` (2) also applies. Cost is
counted from token usage, not from Anthropic's invoice.

## Known limitations

- Web pages is the only source that has run against a real service.
- The marketplace sources have no API client; figures are copied into the CSV.
- "verified" is what the CSV says. The system cannot check it.
- Marketplace sites and pages that refuse robots are not read.
- Web research finds names only, so those products stay unverified until
  figures are imported for the same name or identifier.
- Firecrawl is asked for its basic proxy only. Check their current docs: the
  setting is described as deprecated on some pages.
- Names are merged only on exact normalized match or shared identifier.

## Shortlist and quality filters

`SOVEN_MARKET_DIR=stats/market python -m soven.market shortlist --review stats/market/shortlist-review.json`
is free: it filters stored records and changes none of them. `quality.py` rejects
generic or unbranded names, items that do not fit their category, whole vehicles,
near-duplicates, and evidence that comes only from seller marketing or
encyclopedias. The category and brand rules are word lists, so read the list
before using it. The review file records what was removed by hand, and brands
confirmed on the source page. Its entries are candidates, not proven sellers.

## Product verification (free: no model calls)

1. Put CSV files in `data/market/imports/` (or `$SOVEN_MARKET_DIR/imports`), in the
   layout printed by `python -m soven.market template`. The file name starts with the
   source: `ebay_research`, `amazon_poe`, `amazon_public`, `retailer`,
   `public_research`, or `google_trends__<exact product name>.csv` (the native
   Trends download).
2. `python -m soven.market import` attaches rows to catalogued products only.
3. `python -m soven.market verify "Exact product name" ...` writes the report.

eBay Product Research and Amazon pages are read by you, not by this code. Use
`verified` only for figures the source itself measured; `units_sold` counts as
actual only when verified. An Amazon "N+ bought" badge is a `purchase_indicator`,
never sold units. Figures from one marketplace are labelled as that marketplace
only, are never summed, and earn at most 20 of the 30 sales points.
Imported figures and the reports built on them stay in the private folder.

`quarantine.json` in the results folder withholds pages and products from active
scores and shortlists. Nothing is deleted.
