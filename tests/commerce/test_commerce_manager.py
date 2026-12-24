"""Jobs, schedules, the manager, its SOVEN agent and the command line."""

from datetime import timedelta
from threading import Thread
from types import SimpleNamespace

import pytest

from soven.agent_orchestrator import AgentOrchestrator
from soven.commerce import __main__ as cli
from soven.commerce.errors import SensitiveData
from soven.commerce.keys import create_owner_key
from soven.commerce.jobs import PermanentError
from soven.tool_audit_log import ToolAuditLog
from soven.tool_registry import ToolRegistry

TOKEN = "shpat_" + "0123456789abcdef" * 2


@pytest.fixture
def quiet(manager):
    """A manager without its daily maintenance jobs."""

    manager.schedules.clear()
    return manager


# ---------- jobs ----------

def test_duplicate_events_run_once(quiet):
    seen = []
    quiet.register_job("shopify.order", lambda m, job: seen.append(job["payload"]["order"]))
    for _ in range(3):
        quiet.jobs.enqueue("shopify.order", "shopify:webhook:abc", {"order": 1})
        quiet.run_due()
    assert seen == [1]


def test_failures_back_off_then_give_up(make_manager, clock):
    manager = make_manager(job_max_attempts=3)
    manager.schedules.clear()
    tries = []

    def fail(m, job):
        tries.append(clock())
        raise RuntimeError(f"401 for {TOKEN}")

    manager.register_job("x", fail)
    manager.jobs.enqueue("x", "k")
    assert manager.run_due()["failed"] == 1
    assert manager.run_due()["failed"] == 0        # not due yet
    clock.forward(minutes=1)
    manager.run_due()
    clock.forward(minutes=1)
    assert manager.run_due()["failed"] == 0        # second wait is longer
    clock.forward(minutes=1)
    manager.run_due()
    assert len(tries) == 3
    dead = manager.jobs.dead()[0]
    assert dead["attempts"] == 3 and TOKEN not in dead["last_error"]
    assert "gave up" in " ".join(manager.status()["attention"])


def test_permanent_errors_and_unknown_jobs_are_not_retried(quiet):
    def fail(m, job):
        raise PermanentError("bad order")

    quiet.register_job("x", fail)
    quiet.jobs.enqueue("x", "1")
    quiet.jobs.enqueue("nobody", "2")
    quiet.run_due()
    assert quiet.jobs.counts()["dead"] == 2


def test_a_dead_workers_job_is_taken_over(quiet, clock):
    quiet.jobs.enqueue("x", "k")
    lost = quiet.jobs.claim()
    assert quiet.jobs.claim() is None
    clock.forward(minutes=11)
    taken = quiet.jobs.claim()
    assert taken["id"] == lost["id"] and taken["attempts"] == 2
    assert quiet.jobs.succeed(lost) is False       # the old worker came back late
    quiet.jobs.fail(lost, RuntimeError("late"))
    assert quiet.jobs.counts()["running"] == 1
    assert quiet.jobs.succeed(taken) is True


def test_a_job_that_kills_its_worker_ends(make_manager, clock):
    manager = make_manager(job_max_attempts=1)
    manager.jobs.enqueue("x", "k")
    manager.jobs.claim()
    clock.forward(minutes=11)
    assert manager.jobs.claim() is None
    assert manager.jobs.counts()["dead"] == 1


def test_two_workers_never_share_a_job(quiet):
    for i in range(20):
        quiet.jobs.enqueue("x", str(i))
    claimed = []

    def work():
        while job := quiet.jobs.claim():
            claimed.append(job["id"])

    threads = [Thread(target=work) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == len(set(claimed)) == 20


def test_jobs_cannot_hold_customer_details(quiet):
    with pytest.raises(SensitiveData):
        quiet.jobs.enqueue("x", "k", {"phone": "555-0100"})


# ---------- manager ----------

def test_schedules_run_once_per_interval(quiet, clock):
    ran = []
    quiet.register_job("hourly", lambda m, job: ran.append(1), every=timedelta(hours=1))
    quiet.run_due()
    quiet.run_due()
    assert len(ran) == 1
    clock.forward(hours=1)
    quiet.run_due()
    assert len(ran) == 2


def test_daily_maintenance_checks_and_backs_up(manager, tmp_path):
    assert manager.run_due() == {"paused": False, "succeeded": 2, "failed": 0}
    assert len(list((tmp_path / "backups" / "mock").glob("*.db"))) == 1


def test_old_backups_are_pruned(manager, tmp_path, monkeypatch):
    monkeypatch.setattr("soven.commerce.manager.BACKUPS_KEPT", 2)
    paths = [manager.backup() for _ in range(4)]
    kept = {str(p) for p in (tmp_path / "backups" / "mock").glob("*.db")}
    assert len(kept) == 2 and paths[-1] in kept


def test_pause_stops_all_jobs(make_manager):
    manager = make_manager(paused=True)
    manager.jobs.enqueue("x", "k")
    assert manager.run_due()["paused"] and manager.jobs.counts()["queued"] == 1


def test_status_never_claims_a_connection(make_manager):
    shopify = make_manager(shopify_store="x.myshopify.com",
                           shopify_credentials_present=True).status()["integrations"]["shopify"]
    assert shopify["connected"] is False and "untested" in shopify["detail"]


def test_a_broken_service_does_not_break_status(manager):
    def boom():
        raise RuntimeError("down")

    manager.register_service("shopify", SimpleNamespace(status=boom))
    assert manager.status()["integrations"]["shopify"]["connected"] is False


# ---------- SOVEN ----------

def test_attaches_to_soven_without_approval_powers(manager, tmp_path):
    runtime = SimpleNamespace(tool_registry=ToolRegistry(ToolAuditLog(tmp_path / "t.jsonl")))
    runtime.agent_orchestrator = AgentOrchestrator(runtime)
    runtime.agent_orchestrator.register_default_agents()
    manager.attach(runtime)

    def run(tool, agent="commerce.manager"):
        return runtime.tool_registry.execute(tool, agent, runtime.agent_orchestrator, approved=True)

    assert run("commerce_status")["brand"] == "GREY EVERSTEAD"
    with pytest.raises(PermissionError):
        run("commerce_status", "content")
    assert not [t for t in runtime.tool_registry.list_tools() if "approve" in t]
    agent = runtime.agent_orchestrator.registry.get_agent("commerce.manager")
    assert agent.execute("", runtime)["mode"] == "mock"
    with pytest.raises(ValueError):
        agent.execute("", runtime, {"action": "approve"})


# ---------- command line ----------

@pytest.fixture(scope="module")
def owner_key(tmp_path_factory):
    path = tmp_path_factory.mktemp("keys") / "owner.age"
    return path, create_owner_key(path, "correct horse battery")


@pytest.fixture
def run_cli(monkeypatch, tmp_path, owner_key):
    monkeypatch.setenv("COMMERCE_MODE", "mock")
    monkeypatch.setenv("COMMERCE_PAUSED", "0")
    monkeypatch.setenv("COMMERCE_DB_PATH", str(tmp_path / "cli.db"))
    monkeypatch.setenv("COMMERCE_OWNER_KEY_FILE", str(owner_key[0]))
    monkeypatch.setenv("COMMERCE_OWNER_PUBLIC_KEY", owner_key[1])
    monkeypatch.delenv("COMMERCE_BACKUP_DIR", raising=False)
    monkeypatch.delenv("COMMERCE_BACKUP_PUBLIC_KEY", raising=False)
    return lambda *args: cli.main(list(args))


def pending(run_cli):
    manager = cli.CommerceManager()
    supplier = manager.store.add_supplier("S", "mock", "agent:x")
    return manager, manager.store.request_supplier_status(supplier["id"], "active", "agent:x")["id"]


def test_cli_reports(run_cli, capsys):
    for command in ("status", "approvals", "run-due", "audit", "backup"):
        assert run_cli(command) == 0
    assert "NOT CONNECTED" in capsys.readouterr().out


def test_cli_scripts_cannot_approve(run_cli, monkeypatch):
    manager, request = pending(run_cli)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert run_cli("approve", request) == 2
    assert manager.approvals.get(request)["status"] == "pending"


def test_cli_approval_needs_the_id_typed(run_cli, monkeypatch):
    manager, request = pending(run_cli)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert run_cli("approve", request) == 1
    monkeypatch.setattr("builtins.input", lambda _: request)
    typed = ["wrong passphrase", "correct horse battery"]
    monkeypatch.setattr("getpass.getpass", lambda _: typed.pop(0))
    assert run_cli("approve", request) == 2
    assert manager.approvals.get(request)["status"] == "pending"
    assert run_cli("approve", request) == 0
    assert manager.approvals.get(request)["status"] == "approved"


def test_cli_explains_bad_settings(run_cli, monkeypatch, capsys):
    monkeypatch.setenv("COMMERCE_MODE", "live")
    assert run_cli("status") == 2
    assert "not available" in capsys.readouterr().err
