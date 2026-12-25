# SOVEN Commerce: research, profit and drafts

Phase 2. Everything runs on **simulated data**: `soven/commerce/simulated.py`
is invented, marked `mock`, and can't be stored outside mock mode. No real
supplier, shop or market has been consulted, so don't buy from its results.

    python -m soven.commerce simulate            # all of it, start to finish
    python -m soven.commerce research            # products, best first
    python -m soven.commerce compare GE-MFK-12   # suppliers for one product
    python -m soven.commerce profit --price 24.99 --cost 5.20 --shipping 4.80
    python -m soven.commerce drafts
    python -m soven.commerce draft 1

`profit` stores nothing and works with your own numbers.

## What an order keeps

    price - product - shipping               = gross profit
          - payment fee - expected returns   = the most you can spend on ads
          - advertising                      = kept per order

| Assumption | Value | Where it comes from |
|---|---|---|
| Payment fee | 2.9% + $0.30 | Shopify Basic, US online cards ([pricing](https://www.shopify.com/pricing), seen 2026-12-25) |
| Shopify plan | $39 a month | Same page, paid monthly |
| Advertising per order | $8.00 | A guess; the figure that matters most |
| Return handling | $7.00 | A guess |
| Orders returned | 5% | A guess, used only by `profit`; research needs a figure per product |

A returned order is counted as a full refund with the goods and fee lost.
Sales tax and income tax are left out. Change the values in `profit.py`
(`Assumptions`).

## How a product is judged

1. Each supplier's latest offer is compared on product plus shipping cost. An
   offer can't be used if a cost, stock, delivery time or reliability is
   unknown, it is out of stock, takes over 14 days, scores under 70/100 for
   reliability, or was checked over 7 days ago.
2. The cheapest usable supplier is used to work out what an order keeps at the
   market price.
3. The verdict:

| Verdict | Meaning |
|---|---|
| `promising` | Keeps at least 15% and scores 60 or more |
| `borderline` | Keeps 10% or more, but misses one of those |
| `reject` | Keeps under 10%, or no supplier is good enough |
| `insufficient_data` | Something needed is unknown. It is never guessed |

The score (margin 35, demand 20, competition 15, quality 10, returns 10,
reliability 10) sorts ideas; it doesn't predict sales. The thresholds and
weights are judgement calls, in `research.py` (`Rules`). `basis` is the least
trustworthy kind of figure used; with today's cost guesses it is never better
than `estimate`.

## Suppliers

Every supplier is a `SupplierAdapter` (`suppliers.py`) that says what it can
do. The three mock ones offer prices and stock. None can take an order:
`submit_order` always refuses, and ordering arrives in Phase 4 behind your
approval. One supplier failing doesn't stop the others.

## Drafts

Listings are assembled from the product's recorded facts, without an AI model,
so there is no cost and nothing is made up. Copy is refused if it contains hype,
germ-killing, safety, environmental, certification or delivery claims, warranty
promises, sales pressure or invented reviews. This is a word check: it doesn't
replace reading a draft.

Every draft lists what is left to do. A suggested price is only a suggestion:
nothing here sets a price or publishes. Shipping, returns and contact answers
are left as `[DECIDE: ...]` for you.
