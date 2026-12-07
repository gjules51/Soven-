"""
SOVEN Studio: the parts every channel shares.

A channel is run by five agents, each with one job, and an operator that
runs them in order and keeps going when one piece fails:

    research    finds what to make (candidates, best first, with spares)
    production  turns a candidate into a finished video
    quality     checks the video and its words; a failed check never posts
    publishing  posts to each platform, staying under each one's daily limit
    analytics   reads how earlier posts did, decides today's volume and
                mix, records what went out, writes the report

The operator plans the batch from what analytics learned, swaps in a spare
when a candidate fails production or quality control, and writes every
decision to an operations journal (stats/ops/<channel>.md), so a run can be
checked without reading logs. Channels never share learning: each has its
own history, report, limits and journal.
"""

import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date as date_type, datetime, timedelta, timezone
from pathlib import Path

from soven.base_agent import BaseAgent

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
OPS_DIR = PROJECT_ROOT / "stats" / "ops"

JOURNAL_RUNS_SHOWN = 20
LIMIT_MEMORY_DAYS = 14  # a limit learned from an error is retried after this


@dataclass
class Item:
    """One piece of content moving through a channel's line."""

    id: str
    subject: object
    traits: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)


@dataclass
class Verdict:
    passed: bool
    problems: list = field(default_factory=list)


@dataclass
class Plan:
    """What the operator will do this run (made by the analytics agent)."""

    channel: str
    day: date_type
    target: int                 # posts wanted today
    done: int                   # already posted today
    batch: int                  # to make in this run
    reason: str
    mode: str = "post"          # post, build or list
    now: bool = False           # post right away instead of scheduling
    slots: list = field(default_factory=list)      # go-live time per item (None = now)
    allowance: dict = field(default_factory=dict)  # service -> posts left this run
    learned: object = None
    journal: object = None
    extra: dict = field(default_factory=dict)

    def services_for(self, all_services) -> set:
        """Services that may take one more post in this run."""

        return {s for s in all_services
                if self.allowance.get(s) is None or self.allowance[s] > 0}

    def used(self, results: dict) -> None:
        for service, result in results.items():
            if service in self.allowance and not str(result).startswith("error"):
                self.allowance[service] -= 1


# ---------- agents ----------

class ChannelAgent(BaseAgent):
    """A channel's agent. Registered with SOVEN's AgentRegistry like any
    other agent (task "<channel>.<role>"); execute() runs its main action."""

    role = "agent"
    action = ""
    summary = ""

    def __init__(self, channel: str):
        super().__init__(
            agent_id=f"{channel}.{self.role}",
            name=f"{channel} {self.role}",
            description=self.summary or f"{self.role} for {channel}",
            supported_tasks=[f"{channel}.{self.role}"],
            capabilities=[self.role],
        )
        self.channel = channel

    def execute(self, prompt, runtime, context=None):
        context = context or {}
        return getattr(self, context.get("action") or self.action)(
            **context.get("args", {}))


class ResearchAgent(ChannelAgent):
    role, action = "research", "discover"

    def discover(self, count: int, learned, plan: Plan) -> list[Item]:
        raise NotImplementedError


class ProductionAgent(ChannelAgent):
    role, action = "production", "produce"

    def produce(self, item: Item, plan: Plan) -> Item:
        raise NotImplementedError


class QualityAgent(ChannelAgent):
    role, action = "quality", "inspect"

    def inspect(self, item: Item, plan: Plan) -> Verdict:
        raise NotImplementedError


class PublishingAgent(ChannelAgent):
    role, action = "publishing", "publish"

    def ready(self) -> bool:
        return True

    def publish(self, item: Item, slot: int, plan: Plan) -> dict:
        raise NotImplementedError


class AnalyticsAgent(ChannelAgent):
    role, action = "analytics", "learn"

    def learn(self):
        raise NotImplementedError

    def empty(self):
        raise NotImplementedError

    def plan(self, learned, mode: str, count: int | None, now: bool) -> Plan:
        raise NotImplementedError

    def record(self, item: Item, plan: Plan) -> None:
        raise NotImplementedError

    def report(self, learned, plan: Plan) -> None:
        pass


# ---------- shared helpers ----------

def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        return default


def batches_left(batch_hours: list[int], now: datetime) -> int:
    """This run plus the scheduled runs still to come today."""

    return 1 + sum(1 for hour in batch_hours if hour > now.hour)


def batch_size(target: int, done: int, left: int) -> int:
    return max(0, math.ceil((target - done) / max(1, left)))


def spread_slots(day: date_type, target: int, done: int, batch: int,
                 window=(13, 28), now=None, gap_minutes=10) -> list[str | None]:
    """Go-live times for a batch: the day's target spread evenly over the
    posting window (hours UTC; 28 = 04:00 the next day), continuing after
    what was already posted, never in the past."""

    now = now or datetime.now(timezone.utc)
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) \
        + timedelta(hours=window[0])
    spacing = timedelta(hours=window[1] - window[0]) / max(1, target)
    earliest = now + timedelta(minutes=20)
    slots, last = [], None
    for i in range(batch):
        when = max(start + spacing * (done + i), earliest)
        if last and when < last + timedelta(minutes=gap_minutes):
            when = last + timedelta(minutes=gap_minutes)
        last = when
        slots.append(when.replace(microsecond=0).isoformat().replace("+00:00", "Z"))
    return slots


def parse_window(text: str, default=(13, 28)) -> tuple[int, int]:
    match = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", text or "")
    if not match:
        return default
    start, end = int(match.group(1)), int(match.group(2))
    if end <= start:
        end += 24
    return start, end


def is_limit_error(text: str) -> bool:
    return bool(re.search(r"maximum number|daily limit|limit reached|too many|"
                          r"quota|rate limit|exceeded|large number of posts|"
                          r"wait 24 hours", str(text), re.IGNORECASE))


class PlatformLimits:
    """Posts allowed per platform per day. From the CHANNEL_DAILY_CAPS
    style setting ("youtube=3,tiktok=15"), else what was learned from a
    platform refusing ("maximum number of posts"), else the defaults.
    A learned limit expires after LIMIT_MEMORY_DAYS, so it is re-tested."""

    def __init__(self, path, defaults=None, setting: str = ""):
        self.path = Path(path)
        self.defaults = dict(defaults or {})
        self.setting = setting
        try:
            self.learned = json.loads(self.path.read_text())
        except (FileNotFoundError, ValueError):
            self.learned = {}

    def _configured(self) -> dict:
        caps = {}
        for part in (os.getenv(self.setting) or "").split(","):
            name, _, value = part.partition("=")
            if name.strip() and value.strip().isdigit():
                caps[name.strip().lower()] = int(value)
        return caps

    def cap(self, service: str, today: date_type) -> int | None:
        configured = self._configured()
        if service in configured:
            return configured[service]
        learned = self.learned.get(service)
        if learned:
            age = (today - date_type.fromisoformat(learned["date"])).days
            if age < LIMIT_MEMORY_DAYS:
                return learned["cap"]
        return self.defaults.get(service)

    def hit(self, service: str, used: int, today: date_type) -> None:
        cap = max(1, used)
        self.learned[service] = {"cap": cap, "date": today.isoformat()}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.learned, indent=1, sort_keys=True))


# ---------- journal ----------

class Journal:
    """What each run decided and did: stats/ops/<channel>.jsonl (every run)
    and stats/ops/<channel>.md (the recent runs, readable)."""

    def __init__(self, channel: str, folder=OPS_DIR, echo=print):
        self.channel = channel
        self.folder = Path(folder)
        self.echo = echo
        self.entry = {"channel": channel,
                      "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "events": [], "attention": []}

    def note(self, kind: str, item_id: str = "", detail="") -> None:
        self.entry["events"].append({"kind": kind, "id": item_id, "detail": detail})
        self.echo(f"[{kind}] {item_id}{': ' if item_id and detail else ''}"
                  f"{detail if isinstance(detail, str) else json.dumps(detail)}")

    def attention(self, text: str) -> None:
        """Something a person should look at."""

        if text not in self.entry["attention"]:
            self.entry["attention"].append(text)
        self.echo(f"[attention] {text}")

    def count(self, kind: str) -> int:
        return sum(1 for e in self.entry["events"] if e["kind"] == kind)

    def finish(self, plan: Plan | None, delivered: int) -> dict:
        entry = self.entry
        entry["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if plan:
            entry["plan"] = {"day": plan.day.isoformat(), "mode": plan.mode,
                             "target": plan.target, "done_before": plan.done,
                             "batch": plan.batch, "reason": plan.reason}
        entry["delivered"] = delivered
        if plan and plan.mode == "list":
            return entry
        self.folder.mkdir(parents=True, exist_ok=True)
        log = self.folder / f"{self.channel}.jsonl"
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._write_summary(log)
        return entry

    def _write_summary(self, log: Path) -> None:
        runs = []
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                runs.append(json.loads(line))
            except ValueError:
                continue
        runs = runs[-JOURNAL_RUNS_SHOWN:]
        lines = [f"# Operations journal: {self.channel}", "",
                 "Each run of this channel's agents, newest first. Written by "
                 "the operator (soven/studio).", ""]
        latest = runs[-1] if runs else {}
        if latest.get("attention"):
            lines += ["## Needs attention (latest run)", "",
                      *[f"- {a}" for a in latest["attention"]], ""]
        lines += ["| Started (UTC) | Mode | Today: target / before | This run | Made | "
                  "Rejected | Failed | Why this many |", "|---|---|---|---|---|---|---|---|"]
        for run in reversed(runs):
            plan = run.get("plan") or {}
            events = run.get("events", [])
            rejected = sum(1 for e in events if e["kind"] == "rejected")
            failed = sum(1 for e in events if e["kind"] in ("failed", "publish failed"))
            lines.append(
                f"| {run.get('started', '')[:16].replace('T', ' ')} | {plan.get('mode', '')} "
                f"| {plan.get('target', '')} / {plan.get('done_before', '')} "
                f"| {plan.get('batch', '')} | {run.get('delivered', 0)} | {rejected} "
                f"| {failed} | {plan.get('reason', '')} |")
        problems = [(run.get("started", "")[:10], e) for run in runs[-5:]
                    for e in run.get("events", [])
                    if e["kind"] in ("rejected", "failed", "publish failed", "limit")]
        if problems:
            lines += ["", "## Recent problems", ""]
            for day, event in problems[-15:]:
                detail = event["detail"]
                if not isinstance(detail, str):
                    detail = json.dumps(detail)
                lines.append(f"- {day} {event['kind']} {event['id']}: {detail[:200]}")
        (self.folder / f"{self.channel}.md").write_text("\n".join(lines) + "\n",
                                                         encoding="utf-8")


# ---------- operator ----------

class Operator:
    """Runs one channel's five agents for one batch."""

    def __init__(self, channel: str, research: ResearchAgent,
                 production: ProductionAgent, quality: QualityAgent,
                 publishing: PublishingAgent, analytics: AnalyticsAgent,
                 journal: Journal | None = None):
        self.channel = channel
        self.research, self.production, self.quality = research, production, quality
        self.publishing, self.analytics = publishing, analytics
        self.journal = journal or Journal(channel)

    @property
    def agents(self) -> list[ChannelAgent]:
        return [self.research, self.production, self.quality,
                self.publishing, self.analytics]

    def register(self, registry) -> None:
        for agent in self.agents:
            registry.register_agent(agent)

    def run(self, mode: str = "post", count: int | None = None, now: bool = False,
            after=None) -> int:
        """One batch. after(plan) -> bool: extra work done in the same run
        and journal (e.g. Lost Sheep's Sunday long video); False = failed."""

        journal = self.journal
        try:
            learned = self.analytics.learn()
        except Exception as error:
            learned = self.analytics.empty()
            journal.attention(f"Couldn't read stats, so nothing was learned this run: {error}")

        plan = self.analytics.plan(learned, mode, count, now)
        plan.learned, plan.journal = learned, journal
        journal.note("plan", detail=f"{plan.batch} now ({plan.done}/{plan.target} "
                                    f"done today): {plan.reason}")
        if plan.batch <= 0 and after is None:
            journal.finish(plan, 0)
            return 0
        if mode == "post" and not self.publishing.ready():
            journal.attention("Publishing isn't set up or can't log in; nothing was made.")
            journal.finish(plan, 0)
            return 1

        spares = max(2, plan.batch // 2)
        candidates = []
        if plan.batch > 0:
            try:
                candidates = self.research.discover(plan.batch + spares, learned, plan)
            except Exception as error:
                journal.attention(f"Research failed: {error}")
                journal.finish(plan, 0)
                return 1
            journal.note("research",
                         detail=f"{len(candidates)} candidates for {plan.batch} posts")
        if mode == "list":
            for item in candidates:
                journal.note("candidate", item.id, item.data.get("label", ""))
            journal.finish(plan, 0)
            return 0 if candidates else 1

        delivered = 0
        for item in candidates:
            if delivered >= plan.batch:
                break
            item.data["index"] = delivered
            try:
                self.production.produce(item, plan)
            except Exception as error:
                journal.note("failed", item.id, f"production: {error}")
                continue
            verdict = self.quality.inspect(item, plan)
            if not verdict.passed:
                journal.note("rejected", item.id, "; ".join(verdict.problems))
                continue
            if mode == "build":
                journal.note("built", item.id, str(item.data.get("video", "")))
                delivered += 1
                continue
            try:
                results = self.publishing.publish(item, delivered, plan)
            except Exception as error:
                journal.note("publish failed", item.id, str(error))
                continue
            item.results = results
            if not any(not str(r).startswith("error") for r in results.values()):
                journal.note("publish failed", item.id, results)
                continue
            plan.used(results)
            journal.note("published", item.id, results)
            try:
                self.analytics.record(item, plan)
            except Exception as error:
                journal.attention(f"Couldn't record {item.id} for learning: {error}")
            delivered += 1

        if delivered < plan.batch:
            failed = journal.count("failed") + journal.count("publish failed")
            journal.attention(f"Made {delivered} of {plan.batch} "
                              f"({journal.count('rejected')} rejected by quality control, "
                              f"{failed} failed, {len(candidates)} candidates in all).")
        extra_ok = True
        if after is not None and mode != "list":
            try:
                extra_ok = after(plan)
            except Exception as error:
                journal.note("failed", "", f"extra work: {error}")
                extra_ok = False
        if mode == "post":
            try:
                self.analytics.report(learned, plan)
            except Exception as error:
                journal.attention(f"Couldn't write the report: {error}")
        journal.finish(plan, delivered)
        # Red only when the run mostly failed, so a short day still shows.
        enough = plan.batch <= 0 or delivered >= max(1, math.ceil(plan.batch / 2))
        return 0 if enough and extra_ok else 1
