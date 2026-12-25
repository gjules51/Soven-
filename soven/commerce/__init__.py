"""
SOVEN Commerce: the operating system for GREY EVERSTEAD.

Phase 1 is the foundation every later part stands on:

    config.py      settings from environment variables, checked at startup
    redaction.py   keeps credentials and customer details out of logs and records
    logs.py        SOVEN's logger, with redaction
    database.py    SQLite, migrations, transactions (schema.py holds the tables)
    audit.py       append-only, hash-chained record of every important action
    approvals.py   the human approval gate: single use, bound to one exact action
    keys.py        the owner's signing key and the backup key
    control.py     the kill switch
    backups.py     encrypted backups and safe restores
    jobs.py        background jobs: retries, duplicate protection, schedules
    states.py      which order and job states may follow which
    store.py       products, suppliers, offers, orders, fulfillments, stock, money
    manager.py     the Commerce Manager, which ties them together

Phase 2 adds, on simulated data only (docs/commerce/RESEARCH.md):

    research.py    judges products and compares suppliers
    profit.py      what an order keeps after every cost
    suppliers.py   the supplier interface and the mock suppliers
    builder.py     listing and storefront drafts, checked against brand rules
    simulated.py   the made-up data; simulation.py runs everything on it
    reports.py     tables for the command line

    python -m soven.commerce status

Nothing here contacts Shopify, a supplier or any other service yet. It is
separate from the video system (soven/studio, content, learning): neither
imports the other. Design and decisions: docs/commerce/ARCHITECTURE.md;
security: docs/commerce/SECURITY.md. Needs requirements-commerce.txt.
"""
