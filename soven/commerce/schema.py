"""
The commerce tables, as numbered migrations.

Never edit a migration that has shipped: add the next one. Money is integer
cents, times are UTC text, and database rules (CHECK, UNIQUE, triggers) back
up the Python checks so a bug can't quietly store a bad record.

quality says how far a number can be trusted:
    verified   read from the named source at the given time
    estimate   somebody's or some model's guess
    mock       made up for testing
"""

MIGRATIONS = [
    # 1: Phase 1 foundation
    """
    CREATE TABLE commerce_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

    CREATE TABLE approval_requests (
        id TEXT PRIMARY KEY,
        action TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        summary TEXT NOT NULL,
        payload TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        amount_cents INTEGER CHECK (amount_cents >= 0),
        currency TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending','approved','rejected','expired','used')),
        requested_by TEXT NOT NULL,
        requested_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        decided_by TEXT,
        decided_at TEXT,
        note TEXT NOT NULL DEFAULT '',
        used_at TEXT
    );
    CREATE UNIQUE INDEX one_open_approval ON approval_requests(fingerprint)
        WHERE status IN ('pending','approved');
    CREATE INDEX approvals_by_status ON approval_requests(status, requested_at);

    CREATE TABLE products (
        id INTEGER PRIMARY KEY,
        sku TEXT NOT NULL UNIQUE,
        title TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        price_cents INTEGER CHECK (price_cents >= 0),
        currency TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','archived')),
        external_id TEXT UNIQUE,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE suppliers (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        adapter TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'candidate'
            CHECK (status IN ('candidate','active','suspended')),
        website TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE supplier_offers (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id),
        supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
        supplier_sku TEXT NOT NULL,
        unit_cost_cents INTEGER CHECK (unit_cost_cents >= 0),
        shipping_cents INTEGER CHECK (shipping_cents >= 0),
        currency TEXT NOT NULL,
        quality TEXT NOT NULL CHECK (quality IN ('verified','estimate','mock')),
        source TEXT NOT NULL,
        checked_at TEXT,
        created_at TEXT NOT NULL,
        CHECK (quality <> 'verified' OR (source <> '' AND checked_at IS NOT NULL))
    );
    CREATE INDEX offers_by_product ON supplier_offers(product_id, supplier_id, id);

    CREATE TABLE orders (
        id INTEGER PRIMARY KEY,
        channel TEXT NOT NULL,
        external_id TEXT NOT NULL,
        number TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL,
        resume_status TEXT,
        attention_reason TEXT NOT NULL DEFAULT '',
        total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
        currency TEXT NOT NULL,
        ship_country TEXT NOT NULL DEFAULT '',
        placed_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (channel, external_id),
        CHECK ((status = 'needs_attention') = (resume_status IS NOT NULL))
    );
    CREATE INDEX orders_by_status ON orders(status, placed_at);

    CREATE TABLE order_items (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL REFERENCES orders(id),
        product_id INTEGER REFERENCES products(id),
        sku TEXT NOT NULL,
        title TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity > 0),
        unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
    );
    CREATE INDEX items_by_order ON order_items(order_id);

    -- No fulfillment can exist without an approval, and an approval
    -- or an order+supplier pair can only ever produce one.
    CREATE TABLE fulfillments (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL REFERENCES orders(id),
        supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
        approval_id TEXT NOT NULL UNIQUE REFERENCES approval_requests(id),
        idempotency_key TEXT NOT NULL UNIQUE,
        cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
        currency TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'prepared'
            CHECK (status IN ('prepared','submitted','shipped','delivered','failed','cancelled')),
        supplier_order_id TEXT,
        carrier TEXT,
        tracking_number TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (order_id, supplier_id)
    );

    CREATE TABLE inventory_snapshots (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id),
        supplier_id INTEGER REFERENCES suppliers(id),
        quantity INTEGER CHECK (quantity >= 0),  -- NULL = the source didn't say
        quality TEXT NOT NULL CHECK (quality IN ('verified','estimate','mock')),
        source TEXT NOT NULL CHECK (source <> ''),
        taken_at TEXT NOT NULL
    );
    CREATE INDEX stock_by_product ON inventory_snapshots(product_id, supplier_id, taken_at);

    -- Amounts are positive; the kind says whether money came in or went out.
    CREATE TABLE financial_transactions (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN (
            'sale','product_cost','shipping_cost','platform_fee','payment_fee',
            'advertising','refund','return_cost','other_expense')),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
        currency TEXT NOT NULL,
        order_id INTEGER REFERENCES orders(id),
        source TEXT NOT NULL CHECK (source <> ''),
        external_ref TEXT NOT NULL,
        quality TEXT NOT NULL CHECK (quality IN ('verified','estimate','mock')),
        occurred_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (source, external_ref, kind)
    );
    CREATE INDEX money_by_time ON financial_transactions(occurred_at);
    CREATE TRIGGER money_no_update BEFORE UPDATE ON financial_transactions
        BEGIN SELECT RAISE(ABORT, 'financial records are append-only'); END;
    CREATE TRIGGER money_no_delete BEFORE DELETE ON financial_transactions
        BEGIN SELECT RAISE(ABORT, 'financial records are append-only'); END;

    CREATE TABLE automation_jobs (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL,
        idempotency_key TEXT NOT NULL UNIQUE,
        payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued'
            CHECK (status IN ('queued','running','succeeded','dead')),
        attempts INTEGER NOT NULL DEFAULT 0,
        max_attempts INTEGER NOT NULL CHECK (max_attempts > 0),
        run_at TEXT NOT NULL,
        lease_until TEXT,
        last_error TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX jobs_due ON automation_jobs(status, run_at);

    CREATE TABLE audit_log (
        seq INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK (outcome IN ('ok','denied','failed')),
        details TEXT NOT NULL,
        prev_hash TEXT NOT NULL,
        hash TEXT NOT NULL UNIQUE
    );
    CREATE INDEX audit_by_entity ON audit_log(entity_type, entity_id, seq);
    CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
    CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
    """,
    # 2: signed approvals, and database rules that back them up
    """
    ALTER TABLE approval_requests ADD COLUMN signature TEXT NOT NULL DEFAULT '';
    -- Approved before signatures existed: ask again.
    UPDATE approval_requests SET status = 'expired' WHERE status = 'approved';

    CREATE TRIGGER approval_starts_pending BEFORE INSERT ON approval_requests
        WHEN NEW.status <> 'pending'
        BEGIN SELECT RAISE(ABORT, 'an approval request starts as pending'); END;
    CREATE TRIGGER approval_request_fixed BEFORE UPDATE OF id, action, entity_type, entity_id,
        summary, payload, fingerprint, amount_cents, currency, requested_by, requested_at,
        expires_at ON approval_requests
        BEGIN SELECT RAISE(ABORT, 'an approval request cannot be edited'); END;
    CREATE TRIGGER approval_decision_fixed BEFORE UPDATE OF decided_by, decided_at, note, signature
        ON approval_requests WHEN OLD.status <> 'pending'
        BEGIN SELECT RAISE(ABORT, 'a decision cannot be edited'); END;
    CREATE TRIGGER approval_moves BEFORE UPDATE OF status ON approval_requests
        WHEN NOT ((OLD.status = 'pending' AND NEW.status IN ('approved','rejected','expired'))
               OR (OLD.status = 'approved' AND NEW.status IN ('used','expired')))
        BEGIN SELECT RAISE(ABORT, 'an approval cannot be reopened'); END;
    CREATE TRIGGER approval_no_delete BEFORE DELETE ON approval_requests
        BEGIN SELECT RAISE(ABORT, 'approval requests are kept'); END;

    CREATE TRIGGER supplier_starts_candidate BEFORE INSERT ON suppliers
        WHEN NEW.status <> 'candidate'
        BEGIN SELECT RAISE(ABORT, 'a supplier starts as a candidate'); END;

    CREATE TRIGGER fulfillment_needs_spent_approval BEFORE INSERT ON fulfillments
        WHEN NOT EXISTS (
            SELECT 1 FROM approval_requests WHERE id = NEW.approval_id AND status = 'used'
            AND action = 'place_supplier_order' AND entity_type = 'order'
            AND entity_id = CAST(NEW.order_id AS TEXT) AND amount_cents = NEW.cost_cents)
        BEGIN SELECT RAISE(ABORT, 'a fulfillment needs its own spent approval'); END;
    CREATE TRIGGER fulfillment_fixed BEFORE UPDATE OF order_id, supplier_id, approval_id,
        idempotency_key, cost_cents, currency ON fulfillments
        BEGIN SELECT RAISE(ABORT, 'an approved fulfillment cannot be edited'); END;
    CREATE TRIGGER fulfillment_no_delete BEFORE DELETE ON fulfillments
        BEGIN SELECT RAISE(ABORT, 'fulfillments are kept'); END;
    """,
    # 3: research and drafts
    """
    ALTER TABLE products ADD COLUMN facts TEXT NOT NULL DEFAULT '{}';
    ALTER TABLE products ADD COLUMN facts_quality TEXT NOT NULL DEFAULT 'estimate'
        CHECK (facts_quality IN ('verified','estimate','mock'));
    ALTER TABLE supplier_offers ADD COLUMN delivery_days INTEGER CHECK (delivery_days >= 0);

    CREATE TABLE research_signals (
        id INTEGER PRIMARY KEY,
        product_id INTEGER REFERENCES products(id),
        supplier_id INTEGER REFERENCES suppliers(id),
        name TEXT NOT NULL,
        value INTEGER NOT NULL,
        quality TEXT NOT NULL CHECK (quality IN ('verified','estimate','mock')),
        source TEXT NOT NULL CHECK (source <> ''),
        noted_at TEXT NOT NULL,
        CHECK ((product_id IS NULL) <> (supplier_id IS NULL))
    );
    CREATE INDEX signals_by_owner ON research_signals(name, product_id, supplier_id, id);

    CREATE TABLE product_evaluations (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id),
        offer_id INTEGER REFERENCES supplier_offers(id),
        verdict TEXT NOT NULL
            CHECK (verdict IN ('promising','borderline','reject','insufficient_data')),
        score INTEGER,
        basis TEXT NOT NULL CHECK (basis IN ('verified','estimate','mock')),
        details TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX evaluations_by_product ON product_evaluations(product_id, id);

    -- Drafts are never edited: a change is a new version.
    CREATE TABLE content_drafts (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (version > 0),
        product_id INTEGER REFERENCES products(id),
        body TEXT NOT NULL,
        to_do TEXT NOT NULL,
        basis TEXT NOT NULL CHECK (basis IN ('verified','estimate','mock')),
        created_at TEXT NOT NULL,
        UNIQUE (kind, name, version)
    );
    CREATE TRIGGER drafts_no_update BEFORE UPDATE ON content_drafts
        BEGIN SELECT RAISE(ABORT, 'a draft is not edited; save a new version'); END;
    """,
]
