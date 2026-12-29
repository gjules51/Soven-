# Trading desk (paper only)

Eight plain-code bots that look for trading rules at night, try hard to
disprove them, and trade the survivors with pretend money. No AI decides a
trade, and nothing here can reach a real broker.

| Bot | Does | Writes |
|---|---|---|
| SCOUT | reads every market's price and volume; one web news search | `desk/leads.jsonl` |
| ANALYST | at most 10 idea cards a night: market, rule, who pays, data, costs | `desk/ideas.jsonl` |
| QUANT | tests each on the oldest 70%, next-day opens, double costs | `desk/trials.csv` |
| SKEPTIC | downloads prices again, opens the locked 30% once, six gates | `desk/ledger.jsonl` |
| RISK | sizes and checks every order against `desk/risk.yaml` | `desk/journal.jsonl` |
| EXECUTOR | fills paper orders, planned price next to filled price | `desk/journal.jsonl` |
| AUDITOR | checks every 4 hours, trips the kill switch, Sunday's lesson | `desk/KILL`, `desk/lessons.jsonl` |
| CHIEF | runs the night in order, writes one brief | `desk/brief.md`, `desk/runs.jsonl` |

    python -m soven.trading night     # research, tests, paper orders, brief
    python -m soven.trading check     # fills, stops, limits
    python -m soven.trading brief     # the latest brief
    python -m soven.trading kill "why"

The *Trading desk* workflow runs the night at 00:23 UTC, when the crypto day
has just closed, and a check every 4 hours. GitHub only starts scheduled
workflows from the default branch, so it begins once this is merged.

## Yours to change

`desk/risk.yaml`: account size, risk per trade, daily stop, drawdown limit,
costs and markets. No code writes it. The costs are assumptions: put in your
own broker's.

`desk/KILL` stops every order, **including stop-losses and exits**, as the
blueprint asks. Open positions then stay open until a person deletes the file.

## Reading a PASS

The six gates ask "is this more than luck?", not "is this better than doing
nothing clever?". A rule that simply owns a rising market part of the time can
pass. So each verdict also shows what buying and holding made, and
`beyond_holding_t`: how sure we are that the rule added anything beyond its
share of the market's move. 3 is good, below 2 is weak.

## Known limits

- SCOUT picks markets by what they did lately, and those days are part of the
  locked 30%. That tilts exams slightly in an idea's favour. Paper trading
  after the PASS is the only test on truly unseen prices.
- Today's markets were chosen knowing they survived, which flatters old results.
- Idle cash earns nothing in the tests. Tax is not counted.
- Yahoo's adjusted prices vary in the last decimals between downloads, so a
  trade count can differ by one. RERUN allows 1%.
- About 200 idea versions exist. When they run out, someone has to write new
  rules in `soven/trading/rules.py`; each one raises the bar for all.
- X posts and funding rates are not connected. News is context in the brief
  and never affects a trade.
- An order fills at the next open if it was written within 2 hours of it,
  otherwise at the price when it is filled.
