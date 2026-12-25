"""Listing and storefront drafts, the new commands, and the schema upgrade."""

import json
import sqlite3
from types import SimpleNamespace

import pytest

from soven.agent_orchestrator import AgentOrchestrator
from soven.commerce import __main__ as cli
from soven.commerce import schema, simulation
from soven.commerce.builder import CopyRefused, check_copy, fit, spoken
from soven.commerce.database import CommerceDatabase
from soven.commerce.errors import CommerceError
from soven.commerce.keys import OwnerSigner, create_owner_key
from soven.commerce.research import PROMISING
from soven.tool_audit_log import ToolAuditLog
from soven.tool_registry import ToolRegistry

FACTS = {"contents": ["4 cloths"], "material": "Cotton", "size": "12 in", "care": "Wash warm",
         "uses": ["dusting"]}


def add(manager, sku="KIT", title="Cloth Kit", category="microfiber", **facts):
    return manager.store.add_product(sku, title, "t", category=category,
                                     facts={**FACTS, **facts})["id"]


# ---------- brand rules ----------

@pytest.mark.parametrize("text", [
    "The best cloth", "Kills 99% of germs", "Anti-microbial", "Non-toxic", "Eco friendly",
    "UL listed", "FDA approved", "Free shipping", "20% off today", "Hurry", "Lifetime warranty",
    "Customers love it", "Rated 5 stars", "Tidy up!", "Made in USA", "<b>be&#115;t</b> cloth"])
def test_claims_we_cannot_back_are_refused(text):
    with pytest.raises(CopyRefused):
        check_copy({"a": [text]})


def test_ordinary_copy_passes():
    check_copy(["<ul><li>80% polyester, 20% polyamide</li></ul>", "Use it for tile and grout.",
                "Household essentials, done simply."])


def test_small_text_helpers():
    assert fit("one two three", 9) == "one two" and fit("short", 9) == "short"
    assert spoken(["a"]) == "a" and spoken("ab") == "a and b" and spoken("abc") == "a, b, and c"


# ---------- listings ----------

def test_a_listing_uses_only_recorded_facts(manager):
    draft, new = manager.builder.draft_listing(add(manager), "t")
    body = draft["body"]
    assert new and body["vendor"] == "GREY EVERSTEAD" and body["title"] == "Cloth Kit"
    assert body["bullets"] == ["Includes 4 cloths", "Material: Cotton", "Size: 12 in",
                               "Care: Wash warm"]
    assert len(body["seo_title"]) <= 60 and len(body["seo_description"]) <= 155
    assert "suggested_price_cents" not in body            # never evaluated
    assert "Confirm the price." in draft["to_do"]


def test_long_titles_stay_within_limits(manager):
    draft, _ = manager.builder.draft_listing(
        add(manager, title="Word " * 14 + "Kit", detail="Extra Large Pack"), "t")
    assert len(draft["body"]["title"]) <= 80 and len(draft["body"]["seo_title"]) <= 60


def test_missing_facts_or_category_stop_a_listing(manager):
    with pytest.raises(CommerceError, match="material"):
        manager.builder.draft_listing(add(manager, material=""), "t")
    with pytest.raises(CommerceError, match="category"):
        manager.builder.draft_listing(add(manager, "B", category="toys"), "t")


def test_supplier_text_is_escaped_and_checked(manager):
    draft, _ = manager.builder.draft_listing(
        add(manager, material="<script>alert(1)</script>"), "t")
    assert "<script>" not in draft["body"]["description_html"]
    with pytest.raises(CopyRefused):
        manager.builder.draft_listing(add(manager, "B", care="Disinfects as it cleans"), "t")
    assert len(manager.builder.drafts()) == 1


def test_drafts_are_versioned_and_never_edited(manager):
    product = add(manager)
    first, _ = manager.builder.draft_listing(product, "t")
    again, new = manager.builder.draft_listing(product, "t")
    assert again == first and not new
    with manager.db.transaction() as c:
        c.execute("UPDATE products SET title = 'Cloth Set' WHERE id = ?", (product,))
    second, new = manager.builder.draft_listing(product, "t")
    assert new and second["version"] == 2
    assert [d["id"] for d in manager.builder.drafts()] == [second["id"]]
    assert manager.builder.draft(first["id"]) == first
    with pytest.raises(sqlite3.IntegrityError):
        with manager.db.transaction() as c:
            c.execute("UPDATE content_drafts SET body = '{}'")


# ---------- storefront ----------

def test_storefront_needs_a_listing(manager):
    with pytest.raises(CommerceError):
        manager.builder.draft_storefront("t")


def test_storefront(manager):
    simulation.run(manager)
    drafts = {(d["kind"], d["name"]): d for d in manager.builder.drafts()}
    home = drafts["homepage", "homepage"]["body"]
    handles = {d["body"]["handle"] for (kind, _), d in drafts.items() if kind == "listing"}
    assert set(home["featured"]) <= handles
    assert set(home["collections"]) == {n for kind, n in drafts if kind == "collection"}
    # Promises only the owner can make are left open, and listed.
    faq = drafts["faq", "faq"]
    assert len(faq["to_do"]) == 3 and "return window" in json.dumps(faq["to_do"])
    for draft in drafts.values():
        check_copy(draft["body"])
        assert draft["basis"] == "mock" and draft["to_do"]


def test_rejected_products_leave_the_storefront(manager):
    simulation.run(manager)
    kit = manager.db.one("SELECT id FROM products WHERE sku = 'GE-MFK-12'")["id"]
    manager.research.note_signal("market_price", 900, "mock", "s", product_id=kit)
    manager.research.evaluate(kit, "t")
    manager.builder.draft_storefront("t")
    home = manager.builder.drafts("homepage")[0]
    assert home["version"] == 2 and "microfiber-cleaning-kit" not in home["body"]["featured"]


# ---------- agents ----------

def test_agents_keep_to_their_own_tools(manager, tmp_path):
    runtime = SimpleNamespace(tool_registry=ToolRegistry(ToolAuditLog(tmp_path / "t.jsonl")))
    runtime.agent_orchestrator = AgentOrchestrator(runtime)
    manager.attach(runtime)
    simulation.run(manager)

    def run(tool, agent, **args):
        return runtime.tool_registry.execute(tool, agent, runtime.agent_orchestrator, args,
                                             approved=True)

    assert run("commerce_evaluate", "commerce.research", product_id=1)["sku"] == "GE-MFK-12"
    assert run("commerce_draft_listing", "commerce.store_builder", product_id=1)["version"] == 1
    assert len(run("commerce_compare", "commerce.store_builder", product_id=1)) == 3
    for tool, agent in (("commerce_evaluate", "commerce.store_builder"),
                        ("commerce_draft_listing", "commerce.research"),
                        ("commerce_run_due", "commerce.research"),
                        ("commerce_approvals", "commerce.store_builder")):
        with pytest.raises(PermissionError):
            run(tool, agent)
    registry = runtime.agent_orchestrator.registry
    assert registry.get_agent("commerce.research").execute("", runtime)[0]["verdict"] == PROMISING
    assert len(registry.get_agent("commerce.store_builder").execute("", runtime)) == 13


# ---------- command line ----------

PHRASE = "correct horse battery"


@pytest.fixture(scope="module")
def key(tmp_path_factory):
    path = tmp_path_factory.mktemp("keys") / "owner.age"
    return path, create_owner_key(path, PHRASE)


@pytest.fixture
def run(monkeypatch, tmp_path, key):
    monkeypatch.setenv("COMMERCE_MODE", "mock")
    monkeypatch.setenv("COMMERCE_DB_PATH", str(tmp_path / "cli.db"))
    monkeypatch.setenv("COMMERCE_OWNER_KEY_FILE", str(key[0]))
    monkeypatch.setenv("COMMERCE_OWNER_PUBLIC_KEY", key[1])
    monkeypatch.setattr(cli, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": PHRASE)
    return lambda *args: cli.main(list(args))


def test_check_owner(run, monkeypatch, capsys, caplog, tmp_path):
    assert run("check-owner") == 0
    good = capsys.readouterr()
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": "wrong horse battery")
    assert run("check-owner") == 2
    bad = capsys.readouterr()
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": PHRASE)
    monkeypatch.setenv("COMMERCE_OWNER_PUBLIC_KEY", OwnerSigner.generate().public_key)
    assert run("check-owner") == 2
    other = capsys.readouterr()
    assert "works" in good.out and "different public key" in other.err
    for text in (good.out, good.err, bad.out, bad.err, other.out, other.err, caplog.text):
        assert "horse" not in text
    assert not (tmp_path / "cli.db").exists()             # it touches no records


def test_check_owner_needs_a_person(run, monkeypatch):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False, raising=False)
    assert run("check-owner") == 2


@pytest.mark.parametrize("before", [
    None, "A=1\nB=2", "A=1\nCOMMERCE_OWNER_PUBLIC_KEY=\nB=2\n",
    "A=1\nexport COMMERCE_OWNER_PUBLIC_KEY=junk\nB=2\nCOMMERCE_OWNER_PUBLIC_KEY=old\n"])
def test_a_missing_or_wrong_public_key_can_be_repaired(run, key, monkeypatch, tmp_path, capsys,
                                                       before):
    env = tmp_path / ".env"
    if before is not None:
        env.write_text(before)
    monkeypatch.setenv("COMMERCE_OWNER_PUBLIC_KEY", "")
    assert run("check-owner") == 2 and "--fix" in capsys.readouterr().err
    monkeypatch.setenv("COMMERCE_OWNER_PUBLIC_KEY", "damaged")
    assert run("check-owner", "--fix") == 0
    lines = env.read_text().splitlines()
    assert lines.count(f"COMMERCE_OWNER_PUBLIC_KEY={key[1]}") == 1
    assert [x for x in lines if "OWNER" not in x] == (["A=1", "B=2"] if before else [])
    assert len(lines) == (3 if before else 1) and "horse" not in env.read_text()


def test_a_wrong_passphrase_repairs_nothing(run, monkeypatch, tmp_path):
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": "wrong horse battery")
    assert run("check-owner", "--fix") == 2 and not (tmp_path / ".env").exists()


def test_commands(run, capsys):
    assert run("simulate") == 0 and "SIMULATED DATA" in capsys.readouterr().out
    for args in (["research"], ["compare", "ge-mfk-12"], ["drafts"], ["draft", "1"]):
        assert run(*args) == 0
        assert "SIMULATED DATA" in capsys.readouterr().out, args
    assert run("compare", "nope") == 2 and run("draft", "999") == 2


def test_profit_command(run, capsys, tmp_path):
    costs = ["--cost", "5.20", "--shipping", "4.80"]
    assert run("profit", "--price", "24.99", *costs) == 0
    assert "$4.37" in capsys.readouterr().out
    assert run("profit", "--price", "24.99", *costs, "--ads", "20", "--returns", "2.5") == 0
    assert "no number of orders" in capsys.readouterr().out
    assert run("profit", "--price", "abc", *costs) == 2
    assert run("profit", "--price", "10", *costs, "--returns", "200") == 2
    assert not (tmp_path / "cli.db").exists()


# ---------- upgrading a Phase 1 database ----------

def test_phase_1_records_survive_the_upgrade(tmp_path, monkeypatch):
    import soven.commerce.database as database
    path = tmp_path / "old.db"
    monkeypatch.setattr(database, "MIGRATIONS", schema.MIGRATIONS[:2])
    old = CommerceDatabase(path, "mock")
    assert old.version == 2
    with old.transaction() as c:
        c.execute("INSERT INTO products (sku, title, category, description, currency, created_at, "
                  "updated_at) VALUES ('A','A','','','USD','x','x')")
    monkeypatch.setattr(database, "MIGRATIONS", schema.MIGRATIONS)
    new = CommerceDatabase(path, "mock")
    assert new.version == 3
    row = new.one("SELECT * FROM products")
    assert (row["sku"], row["facts"], row["facts_quality"]) == ("A", "{}", "estimate")
