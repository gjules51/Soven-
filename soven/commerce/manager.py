"""
The Commerce Manager: builds the commerce services, runs scheduled and queued
jobs, and reports the state of the business.

Later phases plug in without changing this file:

    manager.register_service("shopify", service)   # has status() -> dict
    manager.register_job("shopify.order", handler, every=None)

A handler takes (manager, job). It may ask for an approval but can't grant
one: only the owner can, through the command line.
"""

import os
from datetime import timedelta
from pathlib import Path

from soven.base_agent import BaseAgent
from soven.commerce.approvals import ApprovalService
from soven.commerce.audit import AuditTrail
from soven.commerce.backups import encrypt_copy, encrypted_copies
from soven.commerce.builder import StoreBuilder
from soven.commerce.clock import parse, stamp, utc_now
from soven.commerce.config import CommerceConfig, load_config
from soven.commerce.control import ControlSwitch
from soven.commerce.database import CommerceDatabase
from soven.commerce.jobs import JobQueue, PermanentError, Schedule
from soven.commerce.logs import commerce_logger
from soven.commerce.research import ProductResearch
from soven.commerce.store import CommerceStore
from soven.commerce.suppliers import SupplierDirectory, mock_suppliers
from soven.data_backup import MemoryBackup
from soven.data_integrity import DataIntegrity

BACKUPS_KEPT = 14
BACKUP_LATE = timedelta(days=2)


class CommerceManager:

    def __init__(self, config: CommerceConfig | None = None, clock=utc_now):
        self.config = config or load_config()
        self.clock = clock
        self.log = commerce_logger()
        self.db = CommerceDatabase(self.config.database_path, self.config.mode)
        self.audit = AuditTrail(self.db, clock)
        self.control = ControlSwitch(self.db, self.audit, self.config, clock)
        self.approvals = ApprovalService(self.db, self.audit, self.config, self.control, clock)
        self.jobs = JobQueue(self.db, self.audit, self.config.job_max_attempts, clock)
        self.store = CommerceStore(self.db, self.audit, self.approvals, self.config, clock)
        self.research = ProductResearch(self.db, self.audit, self.store, clock)
        self.suppliers = SupplierDirectory(
            self.store, self.research, clock,
            mock_suppliers() if self.config.mode == "mock" else [])
        self.builder = StoreBuilder(self.db, self.audit, self.store, self.research, self.config,
                                    clock)
        self.services, self.handlers, self.schedules = {}, {}, []

        day = timedelta(days=1)
        self.register_job("maintenance.check", _check_records, every=day)
        self.register_job("maintenance.backup", lambda manager, job: manager.backup(), every=day)

    # ---------- plugging in ----------

    def register_service(self, name: str, service) -> None:
        if name in self.services:
            raise ValueError(f"Service already registered: {name}")
        if not callable(getattr(service, "status", None)):
            raise TypeError("A commerce service needs a status() method.")
        self.services[name] = service

    def register_job(self, kind: str, handler, every: timedelta | None = None) -> None:
        if kind in self.handlers:
            raise ValueError(f"Job already registered: {kind}")
        if not callable(handler):
            raise TypeError("A job handler must be callable.")
        self.handlers[kind] = handler
        if every is not None:
            self.schedules.append(Schedule(kind, every))

    # ---------- running ----------

    def run_due(self, limit: int = 50) -> dict:
        """Queue what the schedules call for, then work through due jobs."""

        result = {"paused": bool(self.control.paused()), "succeeded": 0, "failed": 0}
        if result["paused"]:
            self.log.info("commerce is paused; no jobs were run")
            return result
        now = self.clock()
        for schedule in self.schedules:
            self.jobs.enqueue(schedule.kind, schedule.key(now))
        for _ in range(limit):
            if self.control.paused():     # someone hit the switch while we worked
                result["paused"] = True
                break
            job = self.jobs.claim()
            if job is None:
                break
            try:
                handler = self.handlers.get(job["kind"])
                if handler is None:
                    raise PermanentError(f"nothing handles {job['kind']}")
                handler(self, job)
            except Exception as error:
                self.jobs.fail(job, error)
                result["failed"] += 1
            else:
                self.jobs.succeed(job)
                result["succeeded"] += 1
        return result

    def backup(self) -> str:
        """A local copy for quick recovery and, when set up, an encrypted one
        in COMMERCE_BACKUP_DIR."""

        folder = Path(self.config.database_path).parent / "backups" / self.config.mode
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        tool = MemoryBackup(self.config.database_path, folder)
        path = tool.create_backup()["backup_path"]
        for old in tool.list_backups()[BACKUPS_KEPT:]:
            Path(old["path"]).unlink()
        os.chmod(path, 0o600)
        if self.config.backup_dir:
            now = self.clock()
            encrypt_copy(path, self.config.backup_dir, self.config.mode,
                         self.config.backup_public_key, now)
            for old in encrypted_copies(self.config.backup_dir, self.config.mode)[BACKUPS_KEPT:]:
                old.unlink()
            self.db.set_meta("last_encrypted_backup", stamp(now))
        return path

    # ---------- reporting ----------

    def status(self) -> dict:
        report = {
            "brand": self.config.brand,
            "mode": self.config.mode,
            "paused": self.control.paused(),
            "owner_key": bool(self.config.owner_public_key),
            "encrypted_backup": (self.db.meta("last_encrypted_backup") or "never")
            if self.config.backup_dir else "not set up",
            "database": {"path": str(self.config.database_path), "schema": self.db.version,
                         "healthy": DataIntegrity(self.config.database_path).run_check()["healthy"]},
            "audit_intact": not self.audit.verify(),
            "records": self.store.counts(),
            "jobs": self.jobs.counts(),
            "approvals_waiting": len(self.approvals.list("pending")),
            "integrations": self._integrations(),
        }
        report["attention"] = self._attention(report)
        return report

    def _integrations(self) -> dict:
        """What is really connected. Having credentials isn't being connected."""

        config = self.config
        found = {
            "shopify": {"connected": False, "detail":
                        "not built yet (Phase 3); " + (
                            "credentials are set but untested"
                            if config.shopify_store and config.shopify_credentials_present
                            else "no credentials")},
            "suppliers": self.suppliers.status(),
        }
        for name, service in self.services.items():
            try:
                found[name] = service.status()
            except Exception as error:
                self.log.warning("status of %s failed: %s", name, error)
                found[name] = {"connected": False,
                               "detail": f"status check failed ({type(error).__name__})"}
        return found

    def _attention(self, report: dict) -> list[str]:
        items = []
        if report["paused"]:
            items.append(f"Commerce is paused: {report['paused']}.")
        if not report["database"]["healthy"]:
            items.append("The database failed its health check.")
        if not report["audit_intact"]:
            items.append("The audit trail has been altered.")
        if not report["owner_key"]:
            items.append("No owner key yet, so nothing can be approved (run setup-owner).")
        last = report["encrypted_backup"]
        if last == "not set up":
            items.append("Backups are only on this disk (see docs/commerce/SECURITY.md).")
        elif last == "never" or self.clock() - parse(last) > BACKUP_LATE:
            items.append(f"The last encrypted backup is late ({last[:16]}).")
        if report["approvals_waiting"]:
            items.append(f"{report['approvals_waiting']} request(s) waiting for your approval.")
        items += [f"Order {o['number'] or o['external_id']}: {o['attention_reason']}"
                  for o in self.store.orders_needing_attention()]
        items += [f"Job {j['id']} ({j['kind']}) gave up: {j['last_error']}"
                  for j in self.jobs.dead()]
        return items

    # ---------- joining SOVEN ----------

    def attach(self, runtime) -> None:
        """Register with a SOVEN runtime: the agents, their permissions and tools.

        None of the tools can approve, publish or buy anything.
        """

        orchestrator, manager_id = runtime.agent_orchestrator, "commerce.manager"
        research_id, builder_id = "commerce.research", "commerce.store_builder"
        for agent, actions in (
                (CommerceManagerAgent(self), ["read_commerce", "run_commerce_jobs"]),
                (CommerceAgent(research_id, "Product Research",
                               "Judges products, suppliers and margins.",
                               {"ranking": self.research.ranking}),
                 ["read_commerce", "research_products"]),
                (CommerceAgent(builder_id, "Store Builder",
                               "Drafts listings and storefront copy for review.",
                               {"drafts": self.builder.drafts}),
                 ["read_commerce", "draft_store_content"])):
            orchestrator.registry.register_agent(agent)
            orchestrator.permission_manager.register_agent(agent.agent_id, allowed_actions=actions)
        everyone = [manager_id, research_id, builder_id]
        for name, (agents, action, about, handler) in {
            "commerce_status": (everyone, "read_commerce", "State of the commerce operation.", self.status),
            "commerce_approvals": ([manager_id], "read_commerce",
                                   "Requests waiting for the owner.", self.approvals.list),
            "commerce_run_due": ([manager_id], "run_commerce_jobs", "Run due commerce jobs.",
                                 self.run_due),
            "commerce_ranking": (everyone, "read_commerce", "Evaluated products, best first.",
                                 self.research.ranking),
            "commerce_compare": (everyone, "read_commerce", "Compare suppliers for a product.",
                                 self.research.compare),
            "commerce_evaluate": ([research_id], "research_products", "Evaluate a product.",
                                  lambda product_id: self.research.evaluate(
                                      product_id, f"agent:{research_id}")),
            "commerce_draft_listing": ([builder_id], "draft_store_content",
                                       "Draft a product listing for review.",
                                       lambda product_id: self.builder.draft_listing(
                                           product_id, f"agent:{builder_id}")[0]),
        }.items():
            runtime.tool_registry.register_tool(name, about, action, handler,
                                                allowed_agents=agents)


class CommerceAgent(BaseAgent):
    """A SOVEN agent named like the studio's, <domain>.<role>, that can run
    only the actions it was given. The first is its default."""

    def __init__(self, agent_id: str, name: str, description: str, actions: dict):
        super().__init__(agent_id=agent_id, name=name, description=description,
                         supported_tasks=[agent_id], capabilities=["commerce", *actions])
        self._actions = actions

    def execute(self, prompt, runtime, context=None):
        action = (context or {}).get("action", next(iter(self._actions)))
        if action not in self._actions:
            raise ValueError(f"Unknown commerce action: {action}")
        return self._actions[action]()


class CommerceManagerAgent(CommerceAgent):

    def __init__(self, manager: CommerceManager):
        super().__init__(
            "commerce.manager", "Commerce Manager",
            f"Coordinates {manager.config.brand}'s commerce operations.",
            {"status": manager.status, "approvals": manager.approvals.list,
             "run_due": manager.run_due})


def _check_records(manager, job) -> None:
    report = DataIntegrity(manager.config.database_path).run_check()
    problems = manager.audit.verify()
    if not report["healthy"] or problems:
        raise RuntimeError("; ".join(problems) or "the database failed its health check")
