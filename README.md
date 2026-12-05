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

## Content Operations — how it runs

Every day GitHub Actions (`.github/workflows/daily-content.yml`) runs
`python -m soven.content.daily_run`:

1. Pulls the day's saints, feasts, fasting rule and readings (orthocal.info)
2. Claude writes 3 Shorts (saint, scripture, practice) — plus an 8–12 minute
   Gospel video on Sundays
3. Safety review: scripture quotes must match the readings word-for-word
4. OpenAI voice, Orthodox icons (Wikimedia Commons) + stock clips (Pexels)
5. FFmpeg builds the video with captions
6. Uploads to YouTube, scheduled through the day, marked as AI-assisted

Repository secrets: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `PEXELS_API_KEY`,
`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`.
Kill switch: repository variable `SOVEN_CONTENT_PAUSED=1`.

## Trading Desk (System 002) — day-trading research

`soven/trading/` backtests intraday strategies against the goal:
**take profit at 1.2× the risk (1.2R) and win at least 60% of trades**, on at
least 100 trades. At 1.2R the breakeven win rate is 45.5%; at 60% wins each
trade earns +0.32R on average.

```bash
python -m soven.trading.backtest bars.csv            # CSV: time,open,high,low,close,volume
python -m soven.trading.backtest bars.csv --trades   # also print every trade
```

It reports win rate, expectancy, profit factor and max drawdown for the whole
file, the first 70% (in-sample) and the last 30% (out-of-sample). Fills are
pessimistic: next-bar entry, slippage, stop assumed first when a bar touches
both, and every trade closed by the end of the day.

First strategy: opening-range breakout (first 30 min) with VWAP and volume
filters. Position sizing and daily limits are in `risk.py` (1% risk per trade,
stop for the day at −3%, max 3 trades).

This code never places orders. Path: backtest → out-of-sample check → paper
trading for at least a month → a human decides on real money.
