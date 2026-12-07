# Swing portfolio research

Period 2017-08-07 to 2026-12-04. In-sample to 2022-12-31, out-of-sample from 2023-01-01. $100k, 1% risk per trade, max 8 positions, 20% per position, no margin, no new entries after a 3% down day. Correlation cap: skip a signal whose 60-day correlation with a held or chosen stock is above 0.7. Sharpe has no risk-free rate; alpha and beta are from daily returns against SPY.

## Phase 1: selection methods (stock list in `--data`)

Pre-registered rule: qualify by beating the baseline's in-sample Sharpe under at least 3 of 4 exits; best = highest average in-sample Sharpe. Out-of-sample is reported, not used.

| method | avg in-sample Sharpe | exits where it beats baseline (IS) |
|---|---|---|
| low-vol | 0.52 | 2/4 |
| low-vol+corr | 0.48 | 2/4 |
| distance | 0.43 | 2/4 |
| rsi | 0.34 | 2/4 |
| distance+corr | 0.30 | 1/4 |
| random | 0.30 | 1/4 |
| rsi+corr | 0.28 | 1/4 |
| strength | 0.28 | 1/4 |
| random+corr | 0.24 | 1/4 |
| strength+corr | 0.23 | 1/4 |

**Best method: `low-vol`** — no method qualified; this is only the best of a failing field

### In-sample

**target-2r**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 3.6% | 22.2% | 0.32 | 0.16 | 0.31 | 0.9% | 598 | +0.057 | 54.7% |
| distance | 7.4% | 15.9% | 0.56 | 0.46 | 0.32 | 4.5% | 607 | +0.103 | 54.8% |
| strength | 4.0% | 28.4% | 0.33 | 0.14 | 0.32 | 1.4% | 597 | +0.075 | 54.0% |
| low-vol | 7.5% | 18.1% | 0.61 | 0.42 | 0.28 | 4.8% | 619 | +0.133 | 55.7% |
| random | 1.9% | 21.0% | 0.20 | 0.09 | 0.28 | -0.5% | 601 | +0.057 | 54.7% |
| rsi+corr | 3.5% | 22.6% | 0.31 | 0.16 | 0.30 | 0.9% | 578 | +0.040 | 53.2% |
| distance+corr | 2.8% | 18.9% | 0.27 | 0.15 | 0.31 | 0.1% | 589 | +0.063 | 53.3% |
| strength+corr | 3.8% | 28.1% | 0.33 | 0.14 | 0.30 | 1.3% | 571 | +0.073 | 52.3% |
| low-vol+corr | 6.6% | 19.2% | 0.56 | 0.35 | 0.27 | 4.1% | 589 | +0.067 | 53.9% |
| random+corr | 2.8% | 24.0% | 0.27 | 0.12 | 0.29 | 0.3% | 575 | +0.053 | 53.1% |
| baseline | 9.6% | 24.7% | 0.63 | 0.39 | 0.45 | 5.2% | 794 | +0.122 | 70.1% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**target-3r**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 4.8% | 23.5% | 0.39 | 0.20 | 0.31 | 2.0% | 568 | +0.081 | 57.3% |
| distance | 6.2% | 19.6% | 0.49 | 0.32 | 0.31 | 3.4% | 575 | +0.097 | 56.3% |
| strength | 1.8% | 31.5% | 0.19 | 0.06 | 0.33 | -0.8% | 562 | +0.078 | 55.8% |
| low-vol | 7.1% | 17.1% | 0.58 | 0.41 | 0.28 | 4.4% | 578 | +0.120 | 57.6% |
| random | 4.5% | 17.2% | 0.39 | 0.26 | 0.30 | 1.9% | 572 | +0.058 | 56.7% |
| rsi+corr | 6.0% | 22.6% | 0.48 | 0.26 | 0.31 | 3.1% | 546 | +0.064 | 55.4% |
| distance+corr | 6.4% | 17.8% | 0.52 | 0.36 | 0.30 | 3.7% | 559 | +0.092 | 55.0% |
| strength+corr | 2.0% | 25.4% | 0.21 | 0.08 | 0.32 | -0.7% | 549 | +0.043 | 53.8% |
| low-vol+corr | 7.4% | 22.6% | 0.61 | 0.33 | 0.27 | 4.8% | 551 | +0.087 | 55.8% |
| random+corr | 3.1% | 20.8% | 0.29 | 0.15 | 0.29 | 0.5% | 544 | +0.071 | 54.0% |
| baseline | 11.7% | 23.0% | 0.73 | 0.51 | 0.46 | 7.1% | 746 | +0.148 | 70.7% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**connors**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 5.5% | 18.0% | 0.49 | 0.30 | 0.23 | 3.4% | 798 | +0.026 | 33.3% |
| distance | 5.6% | 20.1% | 0.49 | 0.28 | 0.23 | 3.5% | 797 | +0.031 | 33.4% |
| strength | 5.8% | 22.3% | 0.49 | 0.26 | 0.24 | 3.7% | 803 | +0.050 | 32.9% |
| low-vol | 5.7% | 13.9% | 0.54 | 0.41 | 0.22 | 3.7% | 810 | +0.032 | 33.0% |
| random | 5.8% | 14.9% | 0.53 | 0.39 | 0.21 | 3.9% | 805 | +0.053 | 33.1% |
| rsi+corr | 3.5% | 19.9% | 0.35 | 0.18 | 0.21 | 1.6% | 745 | +0.027 | 32.5% |
| distance+corr | 4.3% | 18.8% | 0.41 | 0.23 | 0.22 | 2.3% | 744 | +0.034 | 32.3% |
| strength+corr | 4.0% | 21.9% | 0.38 | 0.18 | 0.22 | 2.1% | 753 | +0.027 | 32.1% |
| low-vol+corr | 5.8% | 16.1% | 0.57 | 0.36 | 0.20 | 3.9% | 754 | +0.040 | 32.0% |
| random+corr | 4.3% | 17.9% | 0.43 | 0.24 | 0.20 | 2.6% | 752 | +0.032 | 31.7% |
| baseline | 3.0% | 29.8% | 0.26 | 0.10 | 0.53 | -1.8% | 2480 | +0.009 | 53.2% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**connors-stop**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 1.2% | 17.1% | 0.17 | 0.07 | 0.17 | -0.2% | 943 | -0.009 | 28.7% |
| distance | 1.3% | 17.0% | 0.17 | 0.08 | 0.19 | -0.3% | 941 | -0.008 | 29.4% |
| strength | 0.8% | 19.9% | 0.12 | 0.04 | 0.18 | -0.7% | 949 | -0.001 | 28.4% |
| low-vol | 3.0% | 15.1% | 0.34 | 0.20 | 0.16 | 1.5% | 953 | -0.003 | 29.1% |
| random | 0.0% | 18.9% | 0.06 | 0.00 | 0.18 | -1.4% | 946 | -0.004 | 28.7% |
| rsi+corr | -0.6% | 19.0% | -0.00 | -0.03 | 0.16 | -1.9% | 869 | -0.022 | 28.0% |
| distance+corr | -0.4% | 23.2% | 0.01 | -0.02 | 0.17 | -1.8% | 868 | -0.016 | 28.1% |
| strength+corr | -0.9% | 21.0% | -0.02 | -0.04 | 0.17 | -2.2% | 878 | -0.018 | 27.5% |
| low-vol+corr | 1.4% | 17.5% | 0.19 | 0.08 | 0.15 | 0.1% | 874 | -0.002 | 27.5% |
| random+corr | -0.9% | 24.1% | -0.03 | -0.04 | 0.16 | -2.2% | 872 | -0.017 | 27.7% |
| baseline | 0.7% | 29.8% | 0.12 | 0.02 | 0.33 | -2.2% | 2893 | +0.008 | 48.9% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

### Out-of-sample

**target-2r**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 2.0% | 19.1% | 0.20 | 0.11 | 0.62 | -8.3% | 547 | +0.068 | 70.5% |
| distance | 1.7% | 17.9% | 0.19 | 0.10 | 0.64 | -9.0% | 548 | +0.060 | 70.8% |
| strength | 4.7% | 18.2% | 0.34 | 0.26 | 0.68 | -6.6% | 542 | +0.073 | 69.2% |
| low-vol | 6.4% | 18.1% | 0.49 | 0.36 | 0.57 | -3.4% | 543 | +0.105 | 71.8% |
| random | 6.3% | 22.1% | 0.45 | 0.29 | 0.63 | -4.4% | 533 | +0.092 | 71.0% |
| rsi+corr | -1.9% | 18.3% | -0.04 | -0.11 | 0.63 | -12.7% | 516 | +0.008 | 68.9% |
| distance+corr | 5.0% | 18.8% | 0.38 | 0.26 | 0.65 | -6.1% | 515 | +0.061 | 68.4% |
| strength+corr | 6.3% | 17.3% | 0.44 | 0.36 | 0.68 | -5.3% | 509 | +0.081 | 67.6% |
| low-vol+corr | 4.4% | 18.9% | 0.37 | 0.24 | 0.56 | -5.2% | 516 | +0.097 | 70.9% |
| random+corr | 6.5% | 20.4% | 0.47 | 0.32 | 0.62 | -4.2% | 512 | +0.081 | 69.2% |
| baseline | 15.6% | 21.7% | 0.81 | 0.72 | 0.84 | 0.7% | 680 | +0.145 | 81.9% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**target-3r**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 5.7% | 16.1% | 0.42 | 0.35 | 0.63 | -5.0% | 515 | +0.072 | 71.5% |
| distance | 3.5% | 17.1% | 0.29 | 0.21 | 0.67 | -7.8% | 511 | +0.090 | 72.2% |
| strength | 5.5% | 20.9% | 0.39 | 0.26 | 0.67 | -5.7% | 506 | +0.097 | 70.8% |
| low-vol | 1.2% | 21.6% | 0.15 | 0.05 | 0.62 | -9.3% | 517 | +0.060 | 73.1% |
| random | 10.3% | 23.9% | 0.64 | 0.43 | 0.66 | -1.1% | 510 | +0.160 | 72.9% |
| rsi+corr | 3.6% | 16.6% | 0.30 | 0.22 | 0.64 | -7.2% | 501 | +0.085 | 70.6% |
| distance+corr | 3.4% | 19.4% | 0.28 | 0.17 | 0.64 | -7.5% | 491 | +0.043 | 71.2% |
| strength+corr | 7.5% | 18.5% | 0.51 | 0.41 | 0.66 | -3.8% | 490 | +0.090 | 69.6% |
| low-vol+corr | 6.4% | 18.2% | 0.48 | 0.35 | 0.60 | -4.0% | 493 | +0.149 | 73.3% |
| random+corr | 7.9% | 19.8% | 0.54 | 0.40 | 0.64 | -3.2% | 483 | +0.128 | 70.1% |
| baseline | 12.9% | 18.4% | 0.68 | 0.70 | 0.85 | -1.7% | 632 | +0.113 | 82.8% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**connors**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 6.1% | 20.8% | 0.47 | 0.29 | 0.44 | -1.4% | 820 | +0.059 | 44.3% |
| distance | 9.1% | 16.8% | 0.67 | 0.54 | 0.44 | 1.5% | 818 | +0.059 | 44.7% |
| strength | 10.6% | 16.7% | 0.76 | 0.63 | 0.44 | 2.9% | 824 | +0.062 | 43.8% |
| low-vol | 9.8% | 17.3% | 0.74 | 0.57 | 0.41 | 2.5% | 823 | +0.066 | 44.8% |
| random | 6.8% | 19.1% | 0.52 | 0.35 | 0.44 | -0.8% | 829 | +0.044 | 44.5% |
| rsi+corr | 6.8% | 15.8% | 0.54 | 0.43 | 0.43 | -0.7% | 771 | +0.057 | 42.9% |
| distance+corr | 8.6% | 16.2% | 0.66 | 0.53 | 0.43 | 1.1% | 761 | +0.054 | 42.9% |
| strength+corr | 9.8% | 14.3% | 0.74 | 0.68 | 0.43 | 2.2% | 776 | +0.054 | 42.0% |
| low-vol+corr | 8.8% | 17.1% | 0.70 | 0.51 | 0.41 | 1.5% | 774 | +0.054 | 42.6% |
| random+corr | 7.3% | 15.2% | 0.57 | 0.48 | 0.43 | -0.2% | 772 | +0.045 | 42.8% |
| baseline | 7.5% | 22.1% | 0.51 | 0.34 | 0.66 | -3.7% | 2075 | +0.020 | 63.6% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**connors-stop**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| rsi | 3.1% | 19.1% | 0.29 | 0.16 | 0.39 | -3.4% | 943 | +0.029 | 39.5% |
| distance | 2.1% | 20.3% | 0.22 | 0.10 | 0.38 | -4.1% | 940 | +0.022 | 39.6% |
| strength | 5.4% | 18.1% | 0.45 | 0.30 | 0.39 | -1.2% | 937 | +0.038 | 39.0% |
| low-vol | 4.2% | 19.5% | 0.38 | 0.21 | 0.35 | -1.8% | 929 | +0.039 | 39.4% |
| random | 1.5% | 19.0% | 0.18 | 0.08 | 0.38 | -4.8% | 939 | +0.028 | 39.5% |
| rsi+corr | 4.5% | 15.0% | 0.41 | 0.30 | 0.36 | -1.8% | 872 | +0.031 | 37.4% |
| distance+corr | 1.9% | 19.9% | 0.21 | 0.09 | 0.37 | -4.3% | 865 | +0.026 | 37.8% |
| strength+corr | 6.6% | 13.6% | 0.56 | 0.49 | 0.38 | 0.1% | 873 | +0.035 | 36.7% |
| low-vol+corr | 3.9% | 18.6% | 0.38 | 0.21 | 0.35 | -2.0% | 857 | +0.042 | 37.2% |
| random+corr | 3.3% | 15.6% | 0.32 | 0.21 | 0.37 | -2.9% | 867 | +0.030 | 37.7% |
| baseline | 5.3% | 17.3% | 0.40 | 0.31 | 0.58 | -4.5% | 2388 | +0.011 | 58.9% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

### Capacity: how many signals each portfolio could act on (full period)

| exit | method | signals available | taken | share taken | avg exposure |
|---|---|---|---|---|---|
| target-2r | rsi | 3772 | 1166 | 30.9% | 61.3% |
| target-2r | random | 3753 | 1147 | 30.6% | 61.5% |
| target-2r | low-vol | 3826 | 1177 | 30.8% | 62.5% |
| target-2r | baseline | 150757 | 1496 | 1.0% | 75.1% |
| target-3r | rsi | 3797 | 1102 | 29.0% | 63.2% |
| target-3r | random | 3796 | 1096 | 28.9% | 63.5% |
| target-3r | low-vol | 3832 | 1115 | 29.1% | 64.1% |
| target-3r | baseline | 150584 | 1400 | 0.9% | 75.8% |
| connors | rsi | 3571 | 1636 | 45.8% | 37.9% |
| connors | random | 3568 | 1652 | 46.3% | 37.9% |
| connors | low-vol | 3596 | 1657 | 46.1% | 37.9% |
| connors | baseline | 154553 | 4585 | 3.0% | 57.6% |
| connors-stop | rsi | 3524 | 1906 | 54.1% | 33.3% |
| connors-stop | random | 3540 | 1900 | 53.7% | 33.2% |
| connors-stop | low-vol | 3589 | 1911 | 53.2% | 33.4% |
| connors-stop | baseline | 155796 | 5316 | 3.4% | 53.1% |

### Does the ranking score predict the trade? (all strategy trades, by quintile)

Quintile 1 is what the ranker picks first. If quintile 1 is not better than quintile 5, the ranking adds nothing.

| exit | ranker | period | Q1 (first) | Q2 | Q3 | Q4 | Q5 (last) | trades / quintile |
|---|---|---|---|---|---|---|---|---|
| connors | rsi | IS | +0.062 | +0.048 | +0.040 | -0.008 | +0.077 | 280 |
| connors | rsi | OOS | +0.001 | +0.051 | +0.187 | +0.037 | +0.135 | 284 |
| connors | distance | IS | +0.131 | +0.002 | +0.048 | +0.043 | -0.005 | 280 |
| connors | distance | OOS | +0.083 | -0.006 | +0.171 | +0.081 | +0.081 | 284 |
| connors | strength | IS | +0.113 | +0.019 | +0.121 | +0.005 | -0.041 | 280 |
| connors | strength | OOS | +0.107 | +0.125 | -0.025 | +0.129 | +0.072 | 284 |
| connors | low-vol | IS | +0.082 | -0.069 | +0.019 | +0.104 | +0.082 | 280 |
| connors | low-vol | OOS | +0.080 | +0.120 | +0.158 | +0.058 | -0.008 | 284 |
| target-2r | rsi | IS | +0.118 | +0.029 | +0.171 | +0.176 | +0.241 | 249 |
| target-2r | rsi | OOS | +0.254 | +0.143 | +0.207 | +0.132 | +0.183 | 238 |
| target-2r | distance | IS | +0.253 | +0.140 | +0.080 | +0.186 | +0.078 | 249 |
| target-2r | distance | OOS | +0.194 | +0.042 | +0.281 | +0.272 | +0.131 | 238 |
| target-2r | strength | IS | +0.130 | +0.148 | +0.237 | +0.197 | +0.023 | 249 |
| target-2r | strength | OOS | +0.188 | +0.159 | +0.177 | +0.185 | +0.211 | 238 |
| target-2r | low-vol | IS | +0.301 | -0.053 | +0.050 | +0.287 | +0.150 | 249 |
| target-2r | low-vol | OOS | +0.121 | +0.255 | +0.328 | +0.182 | +0.034 | 238 |

## Phase 2: S&P 500 with point-in-time membership

Membership: 771 symbols were in the index at some point; 725 have Alpaca data, covering 99.6% of member-days. Missing (46), mostly delisted or renamed: ADT, ARG, BRCM, BXLT, CFN, CMCSK, CNX, COV, CPGX, CVC, DNR, DO, FDO, FDXF, FOSL, GAS, GMCR, GME, HAR, HCBK, HONA, HOT, HSP, JOY, KRFT, LLTC, LO, MJN, MWV, NBR, PCP, PETM, PLL, POM, QEP, RAI, SATS, SIAL, STI, STJ …

A stock can only be bought on days it was in the index (it can still be sold after it leaves). The 'today's members' version lets the 2026 members trade over the whole period, the usual survivorship-biased setup; the gap between the two is the bias.

Data check: Alpaca serves a ticker's current owner, so an old member's file can contain another company's prices (e.g. a reused ticker). 63 raw files had a one-day move above 50%: BBBY 11897% 2025-08-29, PARA 4827% 2021-02-12, FI 3576% 2023-06-07, MNK 2020% 2022-10-27, DO 699% 2022-03-30, SPLS 388% 2026-01-16, POM 353% 2026-10-21, STI 351% 2026-06-04, CHK 280% 2021-02-10, EXE 280% 2021-02-10, FTR 279% 2020-03-20, PLL 236% 2020-09-28, EVHC 210% 2016-12-02, MRNA 177% 2026-08-19, NKTR 156% 2025-06-24, HCP 138% 2021-12-09, GME 135% 2021-01-27, LLL 119% 2022-03-22, DNR 106% 2020-06-08, ANSS 96% 2026-11-23, LUMN 93% 2024-08-06, PX 93% 2021-10-21, MON 92% 2021-03-16, CNX 90% 2017-11-29, ARNC 89% 2020-04-01 …. Each series is split at such moves and at gaps over 10 days, keeping the piece that covers the stock's index membership: 51 cut, 14 dropped (ADT, CNX, DNR, DO, FOSL, GME, NBR, PLL, POM, QEP, STI, TE, TGNA, WIN). A position whose data ends is sold at the last close.

Tradability (strategy and baseline alike): price ≥ $5, 20-day average dollar volume ≥ $10M, planned risk ≥ 1% of price.

### Per-trade edge over the baseline

| exit | universe | period | strategy avg R | baseline avg R | edge | edge t |
|---|---|---|---|---|---|---|
| target-2r | point-in-time | IS | +0.096 | +0.043 | **+0.053** | 3.4 |
| target-2r | point-in-time | OOS | +0.101 | +0.055 | **+0.046** | 2.7 |
| target-2r | today's members | IS | +0.111 | +0.071 | **+0.040** | 2.6 |
| target-2r | today's members | OOS | +0.135 | +0.081 | **+0.053** | 3.1 |
| target-3r | point-in-time | IS | +0.106 | +0.046 | **+0.060** | 3.7 |
| target-3r | point-in-time | OOS | +0.105 | +0.060 | **+0.045** | 2.5 |
| target-3r | today's members | IS | +0.126 | +0.078 | **+0.048** | 2.9 |
| target-3r | today's members | OOS | +0.143 | +0.089 | **+0.054** | 2.9 |
| connors | point-in-time | IS | +0.013 | -0.004 | **+0.017** | 1.8 |
| connors | point-in-time | OOS | +0.047 | +0.001 | **+0.046** | 5.1 |
| connors | today's members | IS | +0.020 | +0.004 | **+0.016** | 1.8 |
| connors | today's members | OOS | +0.057 | +0.007 | **+0.049** | 5.5 |
| connors-stop | point-in-time | IS | -0.005 | -0.006 | **+0.000** | 0.1 |
| connors-stop | point-in-time | OOS | +0.023 | -0.006 | **+0.029** | 3.6 |
| connors-stop | today's members | IS | -0.004 | -0.001 | **-0.004** | -0.5 |
| connors-stop | today's members | OOS | +0.035 | -0.001 | **+0.036** | 4.5 |

Largest single trades (R), to spot data problems: USB 2020-02-18 -14.2R, BA 2020-02-19 -14.1R, DRI 2020-02-26 -13.8R, KDP 2018-01-05 +13.7R, FOX 2019-02-26 -12.7R, FOXA 2019-03-01 -11.9R, FOX 2019-03-01 -11.6R, KDP 2018-01-25 +10.5R

### Portfolio, point-in-time

**target-2r, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 5.4% | 12.7% | 0.54 | 0.43 | 0.22 | 3.2% | 775 | +0.079 | 67.5% |
| rsi | -0.1% | 16.1% | 0.06 | -0.01 | 0.29 | -2.6% | 733 | +0.037 | 68.0% |
| random | 6.8% | 15.1% | 0.57 | 0.45 | 0.29 | 4.1% | 759 | +0.081 | 67.3% |
| baseline | 1.3% | 29.8% | 0.16 | 0.04 | 0.34 | -1.8% | 761 | +0.030 | 72.2% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**target-3r, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 5.5% | 14.9% | 0.54 | 0.37 | 0.22 | 3.4% | 710 | +0.125 | 68.0% |
| rsi | 4.2% | 19.7% | 0.38 | 0.21 | 0.28 | 1.6% | 688 | +0.051 | 68.2% |
| random | 8.0% | 18.4% | 0.66 | 0.43 | 0.28 | 5.2% | 691 | +0.093 | 67.9% |
| baseline | 1.7% | 33.1% | 0.19 | 0.05 | 0.34 | -1.4% | 726 | +0.079 | 72.5% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**connors, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 2.9% | 14.9% | 0.31 | 0.19 | 0.22 | 0.9% | 1427 | +0.023 | 54.4% |
| rsi | 3.4% | 17.3% | 0.33 | 0.20 | 0.24 | 1.4% | 1421 | +0.019 | 54.8% |
| random | -2.6% | 30.0% | -0.14 | -0.09 | 0.26 | -4.9% | 1407 | -0.008 | 55.0% |
| baseline | -5.8% | 50.4% | -0.34 | -0.11 | 0.42 | -9.9% | 2438 | -0.005 | 54.4% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**connors-stop, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 1.8% | 16.4% | 0.24 | 0.11 | 0.17 | 0.3% | 1766 | +0.012 | 49.3% |
| rsi | -1.3% | 26.7% | -0.05 | -0.05 | 0.20 | -3.0% | 1692 | -0.004 | 50.3% |
| random | -2.4% | 26.1% | -0.15 | -0.09 | 0.21 | -4.2% | 1741 | -0.017 | 49.6% |
| baseline | -4.5% | 33.1% | -0.35 | -0.13 | 0.24 | -6.8% | 2822 | -0.013 | 49.4% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**target-2r, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 2.7% | 21.0% | 0.28 | 0.13 | 0.29 | -2.1% | 678 | +0.105 | 84.3% |
| rsi | -1.0% | 20.1% | 0.00 | -0.05 | 0.44 | -8.2% | 643 | +0.048 | 83.6% |
| random | 1.6% | 21.1% | 0.19 | 0.08 | 0.42 | -5.2% | 655 | +0.049 | 84.4% |
| baseline | 8.2% | 22.4% | 0.63 | 0.37 | 0.47 | -0.3% | 664 | +0.097 | 85.4% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**target-3r, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 3.4% | 20.5% | 0.33 | 0.16 | 0.28 | -1.2% | 620 | +0.170 | 85.0% |
| rsi | -0.4% | 20.1% | 0.04 | -0.02 | 0.39 | -6.5% | 617 | +0.058 | 85.0% |
| random | 8.9% | 15.7% | 0.67 | 0.57 | 0.39 | 2.2% | 590 | +0.113 | 84.8% |
| baseline | -0.4% | 27.0% | 0.04 | -0.01 | 0.47 | -8.5% | 624 | +0.019 | 85.8% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**connors, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 7.4% | 15.0% | 0.62 | 0.50 | 0.31 | 2.1% | 1328 | +0.053 | 68.6% |
| rsi | -0.5% | 25.6% | 0.04 | -0.02 | 0.40 | -7.1% | 1284 | +0.013 | 69.7% |
| random | 2.1% | 21.7% | 0.22 | 0.10 | 0.42 | -4.7% | 1297 | +0.017 | 69.4% |
| baseline | -6.0% | 26.7% | -0.42 | -0.23 | 0.36 | -12.3% | 2007 | -0.011 | 66.9% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**connors-stop, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 3.8% | 20.9% | 0.36 | 0.18 | 0.26 | -0.4% | 1620 | +0.022 | 63.5% |
| rsi | -3.1% | 28.0% | -0.18 | -0.11 | 0.34 | -8.8% | 1583 | +0.003 | 64.2% |
| random | 2.0% | 16.8% | 0.21 | 0.12 | 0.35 | -3.9% | 1596 | +0.015 | 64.0% |
| baseline | -7.4% | 28.7% | -0.60 | -0.26 | 0.29 | -12.5% | 2393 | -0.020 | 60.9% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

### Portfolio, today's members (biased)

**target-2r, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 10.4% | 15.1% | 0.88 | 0.69 | 0.24 | 7.8% | 771 | +0.148 | 67.8% |
| rsi | 7.3% | 15.6% | 0.58 | 0.47 | 0.29 | 4.5% | 725 | +0.103 | 67.9% |
| random | 11.1% | 14.1% | 0.85 | 0.78 | 0.30 | 7.9% | 744 | +0.126 | 67.9% |
| baseline | 1.6% | 27.0% | 0.18 | 0.06 | 0.34 | -1.5% | 786 | +0.047 | 72.1% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**target-3r, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 6.7% | 17.8% | 0.60 | 0.38 | 0.24 | 4.3% | 724 | +0.098 | 68.2% |
| rsi | 9.4% | 14.0% | 0.71 | 0.67 | 0.30 | 6.4% | 681 | +0.147 | 68.0% |
| random | 2.8% | 21.0% | 0.27 | 0.13 | 0.30 | 0.1% | 704 | +0.029 | 68.2% |
| baseline | 1.8% | 27.2% | 0.20 | 0.07 | 0.33 | -1.2% | 746 | +0.051 | 72.5% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**connors, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 0.9% | 13.5% | 0.14 | 0.07 | 0.24 | -1.3% | 1446 | +0.019 | 54.3% |
| rsi | 4.1% | 18.6% | 0.39 | 0.22 | 0.25 | 1.9% | 1417 | +0.017 | 54.5% |
| random | 3.1% | 22.1% | 0.31 | 0.14 | 0.26 | 0.9% | 1423 | +0.013 | 54.5% |
| baseline | -2.3% | 33.6% | -0.11 | -0.07 | 0.39 | -6.1% | 2504 | +0.003 | 54.2% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**connors-stop, in-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 3.2% | 9.7% | 0.37 | 0.33 | 0.18 | 1.5% | 1772 | +0.008 | 49.3% |
| rsi | 1.2% | 22.9% | 0.16 | 0.05 | 0.20 | -0.6% | 1700 | -0.000 | 50.2% |
| random | 1.2% | 20.4% | 0.16 | 0.06 | 0.21 | -0.7% | 1744 | -0.014 | 49.4% |
| baseline | -5.2% | 29.6% | -0.43 | -0.18 | 0.24 | -7.6% | 2881 | -0.009 | 49.1% |
| SPY buy & hold | 10.2% | 33.8% | 0.58 | 0.30 | 1.00 | 0.0% | - | - | 100% |

**target-2r, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 4.6% | 19.8% | 0.42 | 0.23 | 0.28 | 0.1% | 670 | +0.109 | 84.1% |
| rsi | 7.6% | 17.9% | 0.57 | 0.42 | 0.40 | 0.9% | 656 | +0.102 | 83.9% |
| random | 6.8% | 17.5% | 0.53 | 0.39 | 0.43 | -0.4% | 651 | +0.066 | 84.1% |
| baseline | 11.9% | 18.5% | 0.84 | 0.64 | 0.50 | 2.6% | 669 | +0.113 | 85.5% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**target-3r, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 4.2% | 17.2% | 0.39 | 0.24 | 0.28 | -0.3% | 623 | +0.150 | 85.1% |
| rsi | 1.3% | 23.1% | 0.16 | 0.06 | 0.42 | -5.5% | 620 | +0.025 | 84.5% |
| random | 5.3% | 18.3% | 0.43 | 0.29 | 0.44 | -1.9% | 594 | +0.043 | 85.0% |
| baseline | 10.2% | 20.7% | 0.74 | 0.50 | 0.48 | 1.5% | 624 | +0.120 | 85.7% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**connors, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 10.8% | 17.7% | 0.85 | 0.61 | 0.30 | 5.4% | 1323 | +0.040 | 68.5% |
| rsi | -1.8% | 28.2% | -0.05 | -0.06 | 0.41 | -8.5% | 1280 | +0.011 | 70.0% |
| random | 5.3% | 24.8% | 0.42 | 0.21 | 0.42 | -1.6% | 1310 | +0.023 | 69.0% |
| baseline | -3.2% | 18.0% | -0.19 | -0.18 | 0.37 | -9.5% | 2008 | -0.009 | 67.0% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

**connors-stop, out-of-sample**

| method | CAGR | max DD | Sharpe | Calmar | beta | alpha / yr | trades | avg R | exposure |
|---|---|---|---|---|---|---|---|---|---|
| low-vol | 6.3% | 23.1% | 0.55 | 0.27 | 0.24 | 2.3% | 1622 | +0.030 | 63.2% |
| rsi | -0.5% | 26.6% | 0.03 | -0.02 | 0.35 | -6.3% | 1580 | +0.016 | 64.3% |
| random | 4.6% | 18.3% | 0.40 | 0.25 | 0.35 | -1.1% | 1616 | +0.012 | 63.8% |
| baseline | -6.6% | 25.6% | -0.50 | -0.26 | 0.31 | -12.0% | 2393 | -0.013 | 61.1% |
| SPY buy & hold | 19.3% | 18.8% | 1.23 | 1.03 | 1.00 | 0.0% | - | - | 100% |

