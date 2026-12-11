# SOVEN
### Personal AI Companion & Multi-Model Command System

## Mission
SOVEN is an expandable personal AI companion and command system designed to coordinate multiple AI models, agents, tools, and automated workflows.

## Core Principles
- Human authority and oversight
- Model independence
- Modular architecture
- Responsible automation
- Security and privacy
- Cost-efficient operations
- Continuous learning and improvement

## Intelligence Network
- Claude — Primary model: reasoning, coordination, content, and code
- OpenAI — Fallback and embeddings for semantic memory
- Gemini — Research and multimodal analysis
- Grok — Social intelligence and trend research

## Departments
1. Content Operations
2. Research and Intelligence
3. Software Development
4. Business Operations
5. Finance and Resource Management

## First Project: Content Operations
Build an automated content-production system for:
- Motivation and philosophy
- Christianity and scripture
- Streamer clips and commentary

Initial target: 5–10 quality-controlled videos daily across supported platforms.

## Development Philosophy
SOVEN will be developed incrementally using no-code tools, programming, cloud services, and AI APIs.

Every component must have a defined purpose, documented behavior, and appropriate permissions.

## Human Authority
SOVEN may research, recommend, create, and execute approved tasks. Financial commitments, sensitive actions, and consequential decisions remain under human control.

## Current Development Stage
Foundation and education.

## Offline Mock Runtime

For local routing and agent-flow checks without provider credentials or
embedding requests, initialize the runtime explicitly in mock-only mode:

```python
from soven.runtime import create_runtime

runtime = create_runtime(mock_only=True)
response = runtime.ask(
    task_type="reasoning",
    prompt="Check the offline runtime",
    use_memory=False,
)
print(response)
```

Mock responses are synthetic and are not model-generated answers. Mock-only
mode supports text prompts; multimodal requests return an unsupported-capability
message. The default runtime mode continues to use the configured live-provider
path.

# SOVEN

Personal AI Companion & Multi-Model Command System

## Mission
Build an expandable AI system that coordinates multiple AI models, agents, tools, and workflows.

## Core Principles
- Human oversight
- Model independence
- Modular architecture
- Security and privacy
- Responsible automation
- Cost control

## Intelligence Network
- Claude — Primary model: reasoning, coordination, content, and code
- OpenAI — Fallback and embeddings for semantic memory
- Gemini — Research and multimodal analysis
- Grok — Social intelligence and trends

## Departments
- Content Operations
- Research and Intelligence
- Software Development
- Business Operations
- Finance and Resource Management

## First Project
System 001 — Content Operations

## Development Status
Foundation and Education

## Content Operations — two channels, run by their own agents

`soven/studio/` runs each channel as an autonomous operation: five agents per
channel (research, production, quality control, publishing, analytics) and an
operator that plans each run from the channel's own results, swaps in a spare
when a video fails, stays under each platform's daily limit, and writes what it
decided to an operations journal. The channels never share learning.

| | **Averageklips** | **Lost Sheep** |
|---|---|---|
| Goal | high-volume discovery | meaningful Orthodox Christian content |
| Per day | 20, always the top of `CLIPS_DAILY_MIN/MAX` (15–20), 7 batches | 5 (`LOST_SHEEP_DAILY_MIN/MAX`), + Sunday Gospel video |
| Research | a core niche of streamers first (`CLIPS_NICHE`: Stable Ronaldo, Lacy, Jynxzi, CaseOh, LosPollosTV...), plus streamers whose clips are getting views here or on bigger channels; trending streamers/games only fill in. Clips are ranked by how fast they're gaining views (views per hour), not total views, so moments go out while they're spreading; at least a quarter from Kick when it has usable clips (`CLIPS_KICK_SHARE`) | the day's saint/readings/feast + subjects it discovers: Church Fathers, saints, scripture study, Christian philosophy, reflections; grounded in real texts (Bible, Wikipedia); never repeats a subject within a year |
| Production | hook in the kind that works, split screen with gameplay, word-by-word captions; post titles written like the big clip channels' (chat-style punchline, one emoji, streamer hashtag) | script from the sources only (fact-checked and rewritten), voice, painted scenes, music |
| Quality control | size, length, sound, black frames, hook text | fact-check again, no repeated titles, size, length, sound, black frames |
| Publishing | TikTok (6 a day) and Instagram through the clips Buffer; YouTube Shorts uploaded directly with its own login (Buffer can't post YouTube; about 10 a day on a new channel) | YouTube (scheduled) + TikTok, Instagram, Facebook (main Buffer) |
| Learns | games, streamers, talking vs gameplay, platform, trending-streamer vs trending-game, length, hook kind, hour | format, opening kind, length, hour |
| Workflow | *Streamer clips* | *Daily content* |
| Journal / report | `stats/ops/averageklips.md`, `stats/clips-report.md` | `stats/ops/lost-sheep.md`, `stats/lost-sheep/report.md` |
| End-of-day review | `stats/ops/averageklips-review.md` | `stats/ops/lost-sheep-review.md` |

Volume always stays at the top of each channel's range: views decide what
gets made, not how much. Every night (*End-of-day review* workflow, 04:37
UTC) each channel looks at which of the last 3 days' posts got views, per
platform, and follows what's working the next day: Averageklips looks up the
streamers whose clips beat the average first and ranks their new clips
higher, and both channels' picks and hooks weigh recent results most. One pick and one hook a batch are always
experiments, so each channel keeps finding new winners.

    python -m soven.studio averageklips --list    # what it would post now
    python -m soven.studio lost-sheep --list
    python -m soven.studio agents                 # all ten agents

Kill switches: repository variables `CLIPS_PAUSED=1`, `SOVEN_CONTENT_PAUSED=1`.

More Averageklips Shorts: Buffer takes only 3 YouTube posts a day. Add
`CLIPS_YOUTUBE_CLIENT_ID`, `CLIPS_YOUTUBE_CLIENT_SECRET` and
`CLIPS_YOUTUBE_REFRESH_TOKEN` as repository secrets (browser-only steps:
[docs/averageklips-youtube.md](docs/averageklips-youtube.md)) and clips past
the 3 go straight to YouTube.

## Trading Desk (System 002) — day trading stocks on Alpaca

`soven/trading/` tests and paper-trades intraday stock strategies.
Targets: **3:1 reward:risk preferred, 2:1 good, never below 1.5:1** (the code
refuses anything lower), and a 60% win-rate goal over 100+ trades.

| Target | Breakeven win rate | Profit per trade at 60% wins |
|-------:|-------------------:|-----------------------------:|
| 1.5R   | 40.0%              | +0.50R                       |
| 2R     | 33.3%              | +0.80R                       |
| 3R     | 25.0%              | +1.40R                       |

Bigger targets get hit less often, so expect the win rate to drop as the
target rises. The backtest shows all three side by side.

**Setup:** in GitHub, Settings > Secrets and variables > Actions, add
`ALPACA_API_KEY_ID` and `ALPACA_API_SECRET_KEY` from your Alpaca *paper*
account.

1. **Backtest** — Actions > *Trading backtest* > Run. Downloads 5-minute bars
   and prints a table per stock (all data, plus the last 30% held out).
   Locally: `python -m soven.trading.fetch SPY QQQ --days 730` then
   `python -m soven.trading.backtest data/bars/*.csv`.
2. **Paper trade** — set the variable `SOVEN_TRADING_ENABLED=1` (and optionally
   `SOVEN_TRADING_SYMBOLS`, `SOVEN_TRADING_REWARD_R`). Every weekday it trades
   the opening-range breakout with bracket orders (stop + take-profit), at most
   one trade per stock, 1% account risk per trade, stops for the day at −3%,
   and closes everything by 3:00 pm New York. The log is attached to each run.

Strategies (all tested at 1.5R, 2R and 3R; `+spy` = only trade with SPY's trend):
- `orb`, `orb+spy` — opening-range breakout (first 30 min) with VWAP/volume filters
- `gap-orb`, `gap-orb+spy` — the breakout only on stocks that gapped 1%+ on 1.5x
  normal opening volume, in the gap's direction
- `vwap-pullback`, `vwap-pullback+spy` — buy dips to a rising VWAP (sell rips
  to a falling one)

The report counts a "hit" only when the take-profit is reached (end-of-day
exits are listed separately), and gives a luck check (t ≥ 2 means the average
profit is unlikely to be chance). Fills in the backtest are pessimistic (next-bar entry, slippage, stop assumed
first when a bar touches both, flat by the close).

**Swing test** — Actions > *Trading backtest* > Run with mode `swing`. Daily bars, long
only, trades held up to 15 days (`--max-hold`), stop 2x ATR, targets 1.5R/2R/3R:
- `pullback` — uptrend (above 50- and 200-day averages) with a sharp 2-day dip (RSI(2) < 10)
- `breakout` — close at a new 20-day high on 1.5x volume, above the 200-day average
- `ema-bounce` — dip to a rising 20-day EMA that closes back above it
- `+spy` versions only buy while SPY is above its 200-day average

Locally: `python -m soven.trading.fetch --universe active100 --timeframe 1Day --days 2500 --out data/daily`
then `python -m soven.trading.swing data/daily/*.csv --market data/daily/SPY.csv`.

**Swing engine (stage 1)** — `swing_engine.py`, `swing_portfolio.py`,
`swing_validate.py` and `swing_paper.py`: the RSI(2) pullback with the SPY
filter, four exit rules (including Connors' original close-above-5-day-average
exit), validation against a buy-any-day baseline, a $100k portfolio backtest
and an end-of-day paper trader that holds overnight. Results and limitations:
[docs/SWING_RESULTS.md](docs/SWING_RESULTS.md).

**Swing research (stage 1b)** — `swing_research.py` compares portfolio selection
methods (RSI, distance below the 5-day average, relative strength, low
volatility, random, each with and without a correlation cap) and re-tests on
every S&P 500 member since 2015 with point-in-time membership
(`universes/sp500_membership.csv`). `swing_api_check.py` checks the Alpaca paper
API. Actions > *Trading backtest* > modes `swing-research`, `paper-api-check`,
`paper-dry-run`. Findings: [docs/SWING_PORTFOLIO_RESEARCH.md](docs/SWING_PORTFOLIO_RESEARCH.md).
The swing paper trader sends no orders unless `SOVEN_SWING_SEND_ORDERS=1`.

Orders only go to Alpaca's paper endpoint; live trading is not built in.
