# Market Intelligence department

Finds and scores products people are buying, in any industry. It researches
and reports only: it never buys, lists or publishes anything.

## Use

    python -m soven.market sources        # what is connected
    python -m soven.market research "kitchen storage"                  # free: your imports only
    python -m soven.market research "kitchen storage" --approve-paid   # adds web research
    python -m soven.market weekly         # rescore stored history, free
    python -m soven.market tracked

Results go to `data/market/` (ignored by git). `SOVEN_MARKET_DIR` changes it.

## Flow

Product Discovery -> Sales Data -> Trend Analysis -> Competitor Research ->
Research Analyst, each passed on with the orchestrator's `handoff`. Sources run
through the tool registry, so each use is permission-checked and audited.

## Data sources

| Source | How it connects | Needs |
|---|---|---|
| Firecrawl | API, discovery only | `FIRECRAWL_API_KEY`, `--approve-paid` |
| Web research (`soven.web`) | Claude web search, else Wikipedia; discovery only | `--approve-paid` |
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

Sales 30, demand growth 20, marketplace performance 15, cross-source 15,
competition 10, consistency 10. Missing data scores 0. Search demand is never
sales. Evidence confidence is scored separately. Rules are in `scoring.py`.

## Limits on spending

`SOVEN_MARKET_MAX_REQUESTS_PER_RUN` (20), `SOVEN_MARKET_MAX_REQUESTS_PER_DAY`
(100), `SOVEN_MARKET_MAX_USD_PER_DAY` (2). Costs are estimates, not invoices.

## Known limitations

- No live connector has been run against a real service yet.
- The marketplace sources have no API client; figures are copied into the CSV.
- "verified" is what the CSV says. The system cannot check it.
- Web research finds names only, so those products stay unverified until
  figures are imported for the same name or identifier.
- Firecrawl is asked for its basic proxy only. Check their current docs: the
  setting is described as deprecated on some pages.
- Names are merged only on exact normalized match or shared identifier.
