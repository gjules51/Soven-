# SOVEN Commerce: architecture

Commerce operations for GREY EVERSTEAD, inside SOVEN. Shopify first; other
marketplaces are later channels, not built.

See also [SECURITY.md](SECURITY.md) (approvals, backups, limits),
[HOSTING.md](HOSTING.md) and [SHOPIFY.md](SHOPIFY.md).

**Status: Phase 1 (foundation).** Nothing is connected to Shopify, a supplier
or any payment service.

## How it fits together

```
 owner (terminal)          SOVEN runtime
   approve / reject          agent + read/run tools (cannot approve)
          |                        |
          +---> Commerce Manager <-+
                 |      |      |
           approvals   jobs   services (Shopify, suppliers: later phases)
                 |      |
                 store (products, orders, fulfillments, money)
                 |
           audit trail + SQLite (data/commerce/<mode>.db)
```

| File | Job |
|---|---|
| `config.py` | Settings from the environment; a bad value stops startup |
| `redaction.py`, `logs.py` | Keep credentials and customer details out of logs and records |
| `schema.py`, `database.py` | Tables, migrations, transactions |
| `audit.py` | Append-only, hash-chained history |
| `approvals.py` | The approval gate |
| `keys.py` | The owner's signing key and the backup key |
| `control.py` | The kill switch |
| `backups.py` | Encrypted backups, safe restores |
| `jobs.py` | Queue, retries, duplicate protection, schedules |
| `states.py`, `store.py` | Order states and business records |
| `manager.py`, `__main__.py` | Coordination, status, command line |

## Reused from SOVEN

`BaseAgent`, the agent and tool registries, `soven.logger`, `soven.settings`
(`.env` loading), `MemorySecurity`'s secret patterns, `DataIntegrity`,
`MemoryBackup` (its files are named `soven_memory_*`; commerce backups are
told apart by folder, `data/commerce/backups/<mode>/`). No existing Python
file was changed, and commerce and the video system don't import each other.

## Decisions

1. **SQLite, one file per mode.** SOVEN already uses it, it is free, and one
   shop's volume is far below its limits. Mock and sandbox records are in
   different files, and a file refuses to open in the other mode.
2. **Business records never go in git.** The repository has been public before. The video
   system's habit of committing `stats/` is not used here, and a database path
   inside the repository but outside `data/` is refused.
3. **Stored approvals, not `approved=True`.** SOVEN's tool permissions trust a
   flag from the caller. A commerce approval is a stored request the owner signs
   with a passphrase-locked key; SOVEN can check the signature but not make one. It is tied to the exact action, item, amount and details, works
   once, and expires. The gated list is code, not a setting.
4. **The database enforces the important rules too.** A fulfillment can't exist
   without an approval; an order and supplier pair can have only one; the audit
   and money tables refuse edits and deletes.
5. **One duplicate guard for all events.** Every job has a key accepted once.
   Phase 3 will use Shopify's webhook id, so a resent webhook adds nothing. No
   separate webhook table is needed.
6. **Jobs may run twice; supplier orders may not.** After a crash a job is
   taken over and repeated, so handlers must be repeatable. A supplier order
   also carries its own `idempotency_key` for Phase 4 to use. Where a supplier
   can't deduplicate, an uncertain submission must go to `needs_attention`
   rather than be retried.
7. **No customer details are stored.** Shopify holds names, emails and
   addresses; they will be fetched when needed. Jobs and approvals refuse them.
8. **Money is whole cents**, and floats are refused.
9. **Every outside number says where it came from**: `verified` (needs a source
   and a time), `estimate` or `mock`. Unknown is stored as unknown, never 0.
10. **Pause stops everything**: `pause` (or `COMMERCE_PAUSED=1`) stops jobs and
    blocks actions that were already approved. `pause` also reaches a process
    that is already running; the setting is read at startup.
11. **Separate packages.** `requirements-commerce.txt` holds the two encryption
    packages, so the video workflows' installs don't change.
12. **age for encryption** instead of a home-made format, so backups can be
    opened without SOVEN.

## Orders

    received -> validated -> awaiting_approval -> submitted -> shipped -> delivered

An unfinished order can stop at `needs_attention` and then only return to where
it was or, before shipping, be cancelled.

## Limits to know about

- **Approval doesn't protect against someone who controls the machine**, the
  settings or the database file. It stops agents, jobs and scripts.
- **The audit trail shows edits, not a cut-off end.** Removing the newest rows
  with direct file access can't be detected from the file alone.
- **Backups are on the same disk until you set up encrypted ones.** Do it
  before real orders ([SECURITY.md](SECURITY.md)).
- **One purchase limit, no monthly budget yet.** That needs Phase 5's ledger.
- **US dollars only.**

## Hosting

GitHub Actions runs the video system but can't run this: its disk is wiped
after each run, and it can't receive webhooks. Options: [HOSTING.md](HOSTING.md). From Phase 3, commerce needs one
small always-on machine with a persistent disk and an HTTPS address. Phases 1
and 2 run on any computer.

## Phases

1. **Foundation (built).** Everything above.
2. **Research and drafts (built, on simulated data).** See
   [RESEARCH.md](RESEARCH.md).
3. Shopify: official GraphQL Admin API with a Dev Dashboard app (client id and
   secret exchanged for short-lived tokens), signed webhooks, product sync,
   order handling.
4. Real suppliers, fulfillment, stock and tracking.
5. Financial reporting, dashboard, alerts.

A later phase adds `manager.register_service(name, service)` and
`manager.register_job(kind, handler, every=...)`, and new tables as the next
migration in `schema.py`.
