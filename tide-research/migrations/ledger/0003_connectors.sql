-- Connector state (Workstream: production sync). Cursors and dead letters are operational state:
-- losing them never loses facts (reconciliation re-derives everything), it only costs re-fetching.

CREATE TABLE connector_cursors (
    tenant TEXT NOT NULL,
    source_instance TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    name TEXT NOT NULL,                -- 'changes' | 'acl' | adapter-specific
    value TEXT NOT NULL,
    updated_epoch INTEGER NOT NULL,
    PRIMARY KEY (tenant, source_instance, scope_id, name)
);

CREATE TABLE connector_dead_letters (
    dead_letter_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant TEXT NOT NULL,
    source_instance TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    record_key TEXT,                   -- NULL when the record could not even be identified
    error TEXT NOT NULL,
    payload TEXT NOT NULL,
    recorded_epoch INTEGER NOT NULL
);

CREATE INDEX connector_dead_letters_scope ON connector_dead_letters (tenant, source_instance, scope_id);

CREATE TABLE webhook_deliveries (
    tenant TEXT NOT NULL,
    source_instance TEXT NOT NULL,
    delivery_id TEXT NOT NULL,
    received_epoch INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    PRIMARY KEY (tenant, source_instance, delivery_id)
);
