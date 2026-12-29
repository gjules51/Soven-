# Prop-firm evaluation simulation

Full table: [prop_sim_report.md](prop_sim_report.md). Code: `soven/trading/prop_sim.py`, workflow mode `prop-sim`.

Noise breakout (both sides, futures can short) on MNQ, signals from QQQ 1-minute bars 2018-2026.
Typical $50k rules: +$3,000 target, $2,000 end-of-day trailing loss (stops at the start balance),
$1,000 daily cap, best day under 50% of profit, $2.50/contract round trip, $50/month fee.
"Funded kept" is the average 3-month take (90% split) per funded account, blown accounts counted as $0.

| MNQ | pass % (all / 2023-26) | trading days to pass | fees per pass | funded blown in 3 months | funded kept, 3 months |
|---|---|---|---|---|---|
| 1 | 90 / 76 | ~140-240 | ~$530-730 | 3-11% | ~$1,100 |
| 2 | 79 / 56 | ~60-120 | ~$350-410 | 12-26% | ~$1,700-2,400 |
| **3** | **69 / 54** | **~40-70** | **~$260-300** | **22-34%** | **~$2,400-4,200** |
| 5 | 51 / 50 | ~30-35 | ~$210-250 | 35-39% | ~$4,300-6,400 |

- Bigger size passes faster but fails and blows up more; 3 MNQ is the balance point.
- Long-only and the 1% stop paper rules are much weaker on futures; both sides is the version to use.
- Caveats: only end-of-day balances are checked (firms with intraday trailing limits are harder);
  the daily cap is applied exactly; 2023-26 is weaker than 2018-22; many cells were compared, so the
  best ones are somewhat lucky. Automated trading rules differ by firm and must be checked.

## Size that shrinks as losses grow (tested, not adopted)

Noise, both sides: 3 MNQ, then 2 after -$500 and 1 after -$1,000, against a fixed 3 MNQ.

| | pass % all / 2023-26 | funded blown % all / 2023-26 | funded 3-month kept, all / 2023-26 | fees per pass |
|---|---|---|---|---|
| fixed 3 | 69 / 55 | 34 / 22 | $2,439 / $4,388 | $294 |
| shrinking | 76 / 55 | 8 / 26 | $1,351 / $1,559 | $564 |

No improvement in 2023-2026, so the rules are unchanged. Confluence with shrinking size passed
more often in 2023-26 (67-71% against 56%) but kept much less; it is one of many cells compared.
