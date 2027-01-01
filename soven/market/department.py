"""The Market Intelligence department: wires its agents and sources into a
SOVEN runtime and runs a research session.

Nothing shared is modified: agents, permissions and tools are registered
through the runtime's existing orchestrator and tool registry.
"""

import uuid
from dataclasses import dataclass, field

from soven.logger import logger
from soven.market import monitor, report
from soven.market.agents import AGENTS
from soven.market.limits import Budget
from soven.market.models import ResearchSession, now_utc
from soven.market.sources import default_adapters
from soven.market.sources.base import Query
from soven.market.store import MarketStore


@dataclass
class RunState:
    session: ResearchSession
    query: Query
    catalog: object
    selected: set
    approve_paid: bool
    observations: list = field(default_factory=list)
    touched: set = field(default_factory=set)
    saved: int = 0
    report: dict = field(default_factory=dict)
    consulted: list = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.session.errors.append(message)
        logger.warning(f"market session {self.session.id}: {message}")


class MarketIntelligence:

    def __init__(self, runtime, store=None, adapters=None, budget=None,
                 extraction_cost=0.05, claude=None):
        self.runtime = runtime
        self.store = store or MarketStore()
        self.budget = budget or Budget(self.store.folder / "spend.jsonl")
        self.claude = claude      # metered; the only paid model path when given
        self.adapters = adapters if adapters is not None else \
            default_adapters(self.budget, claude=claude)
        self.extraction_cost = extraction_cost
        self.run_state = None
        self.agents = self._register()

    def ask(self, runtime, prompt: str) -> str:
        if self.claude:
            return self.claude.complete(prompt)
        self.budget.spend("model_extraction", self.extraction_cost)
        return runtime.ask("research", prompt, use_memory=False)

    def spending(self) -> dict:
        if not self.claude:
            return {}
        by_purpose = {}
        for call in self.claude.calls:
            by_purpose[call["purpose"]] = by_purpose.get(call["purpose"], 0) + call["usd"]
        return {"limit_usd": round(self.claude.limit, 2),
                "spent_usd": round(self.claude.spent, 4), "calls": len(self.claude.calls),
                "by_purpose": {k: round(v, 4) for k, v in by_purpose.items()},
                "stopped": self.claude.stopped}

    def _register(self) -> dict:
        orchestrator = self.runtime.agent_orchestrator
        agents = {}
        for cls in AGENTS:
            agent = cls(self)
            orchestrator.registry.register_agent(agent)
            orchestrator.permission_manager.register_agent(
                agent.agent_id, agent.actions,
                ["use_paid_api"] if "use_paid_api" in agent.actions else None)
            agents[agent.agent_id] = agent
        for name, adapter in self.adapters.items():
            action = ("use_paid_api" if adapter.paid else "read_sources")
            self.runtime.register_tool(
                f"market_collect_{name}", f"Collect market data from {name}.", action,
                lambda query, adapter=adapter: adapter.collect(query),
                allowed_agents=list(agents))
        return agents

    def research(self, text: str, market: str = "US", category: str = "",
                 sources=None, approve_paid: bool = False, categories=()) -> dict:
        """One research run. Paid sources run only with approve_paid=True."""

        if not str(text or "").strip():
            raise ValueError("A research question is required.")
        selected = set(sources or self.adapters)
        unknown = selected - set(self.adapters)
        if unknown:
            raise ValueError(f"Unknown sources: {', '.join(sorted(unknown))}")

        session = ResearchSession(uuid.uuid4().hex[:12], " ".join(text.split()),
                                  market.upper(), now_utc().isoformat(timespec="seconds"),
                                  category)
        self.run_state = RunState(session, Query(session.query, session.market, category,
                                        categories=[c.strip() for c in categories if c.strip()]),
                                  self.store.load_catalog(), selected, bool(approve_paid))
        self.budget.start_run()
        before = monitor.latest_scores(self.store)
        order = [cls.agent_id_name for cls in AGENTS]
        task = self.runtime.create_shared_task(order[0], order[1:],
                                               {"question": session.query, "session": session.id})
        task_id = task["task_id"]
        try:
            self.agents[order[0]].execute(session.query, self.runtime)
            for sender, receiver in zip(order, order[1:]):
                self.runtime.handoff_agent(
                    task_id, sender, receiver,
                    f"Continue market research session {session.id}",
                    task_type=self.agents[receiver].task, use_memory=False)
        except Exception as error:
            session.status = "failed"
            self.run_state.fail(f"run stopped: {type(error).__name__}: {error}")
            self._finish(task_id, order[0])
            raise

        session.status = "completed_with_errors" if session.errors else "completed"
        session.product_keys = sorted(self.run_state.touched)
        data = self.run_state.report
        data["alerts"] = monitor.alerts(before, monitor.latest_scores(self.store))
        self._finish(task_id, order[0])
        self.store.save_report(f"report-{session.id}", report.markdown(data), data)
        return data

    def _finish(self, task_id, owner) -> None:
        session = self.run_state.session
        session.finished_at = now_utc().isoformat(timespec="seconds")
        self.store.save_catalog(self.run_state.catalog)
        self.store.save_session(session.to_dict())
        self.runtime.update_shared_task_status(
            task_id, owner, "failed" if session.status == "failed" else "completed")
