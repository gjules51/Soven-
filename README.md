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

| | **YourDailyMindEater** (id `averageklips`) | **Lost Sheep** |
|---|---|---|
| Goal | warrior-philosophers, philosopher-kings, Stoics and great thinkers: how they lived, their mindset, what they did, what to learn | meaningful Orthodox Christian content |
| Per day | 5 Shorts (`AVERAGEKLIPS_DAILY_MIN/MAX`), + an in-depth 10-12 minute YouTube video on one person's life on Wed and Sat (`AVERAGEKLIPS_LONG_DAYS`) | 5 (`LOST_SHEEP_DAILY_MIN/MAX`), + Sunday Gospel video |
| Research | Stoics, great thinkers, true stories, big ideas, discipline; grounded in verified quotes (Wikiquote, without its disputed/misattributed sections) and Wikipedia; searches the web for what is pulling views and for each subject; never repeats a subject within a year | the day's saint/readings/feast + subjects it discovers; grounded in real texts (Bible, Wikipedia); never repeats a subject within a year |
| Production | script from the sources only (every quote word for word), deep calm narrator, painted cinematic scenes, piano | script from the sources only (fact-checked and rewritten), voice, painted scenes, chant |
| Quality control | exact quotes, no hype/advice it must not give, no repeated titles, size, length, sound, black frames | fact-check again, no repeated titles, size, length, sound, black frames |
| Publishing | its own Buffer (TikTok, Instagram, YouTube) and, with its own YouTube login, YouTube directly | YouTube (scheduled) + TikTok, Instagram, Facebook (main Buffer) |
| Learns | format, opening kind, length, hour + lessons from best vs worst posts | the same |
| Workflow | *Averageklips* | *Daily content* |
| Journal / report | `stats/ops/averageklips.md`, `stats/averageklips/report.md` | `stats/ops/lost-sheep.md`, `stats/lost-sheep/report.md` |

    python -m soven.studio averageklips --list    # today's subjects
    python -m soven.studio lost-sheep --list
    python -m soven.studio agents                 # all ten agents
    python -m soven.knowledge                     # what each channel has learned

Kill switches: repository variables `AVERAGEKLIPS_PAUSED=1`, `SOVEN_CONTENT_PAUSED=1`.

### How the agents get smarter

- **Web research** (`soven/web.py`): agents search the live web with Claude's
  web search tool (uses `ANTHROPIC_API_KEY`). If that fails, they fall back to
  Wikipedia search, and the journal records which route worked and why the
  other failed. The tools are also registered in SOVEN's tool registry.
- **Memory that survives** (`soven/knowledge.py`): GitHub wipes its machines
  after every job, so each channel's knowledge lives in the repo
  (`stats/knowledge/<channel>.jsonl`) and is saved at the end of each run:
  lessons, research findings, and problems with the workaround that worked.
- **Learning from results**: every two days, once 6 posts have stats, Claude
  compares the channel's best and worst posts using the real numbers and
  writes 2-4 lessons. Every later script is told them; a lesson that keeps
  being confirmed gets stronger, and one the numbers contradict is replaced.
- **Nightly review** (*End-of-day review*, 04:37 UTC): which formats and
  openings beat the average, and what bigger channels like ours are doing.

Tests run in their own *Tests* workflow on every push, so a failing test is
flagged there and never stops a day's videos.

More Averageklips Shorts on YouTube: Buffer takes only 3 YouTube posts a day.
Add `CLIPS_YOUTUBE_CLIENT_ID`, `CLIPS_YOUTUBE_CLIENT_SECRET` and
`CLIPS_YOUTUBE_REFRESH_TOKEN` as repository secrets (browser-only steps:
[docs/averageklips-youtube.md](docs/averageklips-youtube.md)) and every video
goes straight to YouTube.

## Commerce — GREY EVERSTEAD

`soven/commerce/` is the foundation of a Shopify-first commerce operation:
a database, background jobs, an audit trail and an approval gate that only the
owner can pass. On simulated data it also researches products, compares
suppliers, works out profit and drafts listings and storefront copy
([docs/commerce/RESEARCH.md](docs/commerce/RESEARCH.md)). It is separate from the video system. **Nothing is connected
yet**: no Shopify, no supplier, no spending.

    pip install -r requirements.txt -r requirements-commerce.txt
    python -m soven.commerce setup-owner      # once: your approval passphrase
    python -m soven.commerce check-owner      # tests the passphrase, changes nothing
    python -m soven.commerce simulate         # research, profit and drafts on made-up data
    python -m soven.commerce status
    python -m soven.commerce approvals        # what is waiting for you
    python -m soven.commerce approve <id>     # asks for your passphrase
    python -m soven.commerce run-due          # scheduled and queued jobs
    python -m soven.commerce audit

Kill switch: `python -m soven.commerce pause`. Security and encrypted backups:
[docs/commerce/SECURITY.md](docs/commerce/SECURITY.md). Design, decisions and phases:
[docs/commerce/ARCHITECTURE.md](docs/commerce/ARCHITECTURE.md).
