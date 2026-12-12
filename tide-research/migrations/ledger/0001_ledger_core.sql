-- TIDE research ledger (SQLite), schema revision 1. Proposal r1 §2–§3; contracts C-02 to C-05.
-- Valid time: INTEGER microseconds since the Unix epoch (UTC), NULL = open end.
-- Transaction time: INTEGER global commit epochs, NULL = open end. Epoch 0 is the documented initial epoch.
-- Types and constraints are restricted to what PostgreSQL also supports.

CREATE TABLE ledger_meta (
    singleton      INTEGER PRIMARY KEY CHECK (singleton = 1),
    lineage_id     TEXT    NOT NULL,          -- changes on restore/replacement so old epochs never look current
    schema_version INTEGER NOT NULL
);

-- One row per committed unit of work. Epochs are global and strictly increasing.
CREATE TABLE commits (
    epoch        INTEGER PRIMARY KEY CHECK (epoch > 0),
    tenant       TEXT    NOT NULL,
    kind         TEXT    NOT NULL CHECK (kind IN ('restore', 'versions', 'checkpoint')),
    unit_id      TEXT    NOT NULL UNIQUE,     -- idempotency identity of the unit
    payload_hash TEXT    NOT NULL
);

CREATE TABLE tenant_heads (
    tenant              TEXT    PRIMARY KEY,
    data_epoch          INTEGER NOT NULL DEFAULT 0,
    policy_epoch        INTEGER NOT NULL DEFAULT 0,
    coverage_generation INTEGER NOT NULL DEFAULT 0,
    mapping_generation  INTEGER NOT NULL DEFAULT 0
);

-- Append-only fact versions. The only permitted update is closing tx_to (exactly once).
CREATE TABLE fact_versions (
    tenant               TEXT    NOT NULL,
    fact_id              TEXT    NOT NULL,
    version              TEXT    NOT NULL,
    relation             TEXT    NOT NULL,
    k1                   TEXT,                -- primary join key of the relation (indexed)
    k2                   TEXT,                -- secondary join key of the relation (indexed)
    fields               TEXT    NOT NULL,    -- canonical JSON of the typed fields
    valid_from           INTEGER NOT NULL,
    valid_to             INTEGER,
    tx_from              INTEGER NOT NULL CHECK (tx_from >= 0),
    tx_to                INTEGER,
    resource_id          TEXT    NOT NULL,
    source_id            TEXT    NOT NULL,
    source_version       TEXT    NOT NULL,
    source_resource_id   TEXT    NOT NULL,
    additional_resources TEXT    NOT NULL,    -- canonical JSON list
    additional_sources   TEXT    NOT NULL,    -- canonical JSON list
    time_basis           TEXT    NOT NULL CHECK (time_basis IN ('effective', 'observed')),
    content_hash         TEXT    NOT NULL,    -- hash of every column except tx_to
    PRIMARY KEY (tenant, fact_id, version),
    CHECK (valid_to IS NULL OR valid_from < valid_to),
    CHECK (tx_to IS NULL OR tx_from < tx_to)
);
CREATE INDEX ix_fact_versions_k1 ON fact_versions (tenant, relation, k1);
CREATE INDEX ix_fact_versions_k2 ON fact_versions (tenant, relation, k2);
CREATE INDEX ix_fact_versions_known ON fact_versions (tenant, tx_from, tx_to);

-- Source-scope coverage certificates, versioned in transaction time.
-- partition_key is a canonical key value or '*' for the whole relation.
CREATE TABLE coverage (
    tenant        TEXT    NOT NULL,
    relation      TEXT    NOT NULL,
    partition_key TEXT    NOT NULL,
    complete      INTEGER NOT NULL CHECK (complete IN (0, 1)),
    reason        TEXT    NOT NULL,           -- internal only; never returned to users
    tx_from       INTEGER NOT NULL,
    tx_to         INTEGER,
    CHECK (tx_to IS NULL OR tx_from < tx_to)
);
CREATE INDEX ix_coverage_lookup ON coverage (tenant, relation, partition_key);

-- Pinned workflow mapping manifests (C-03).
CREATE TABLE workflow_mappings (
    tenant     TEXT    NOT NULL,
    scope      TEXT    NOT NULL,              -- canonical EntityId token
    revision   TEXT    NOT NULL,
    digest     TEXT    NOT NULL,
    payload    TEXT    NOT NULL,              -- canonical JSON {status, priority}
    valid_from INTEGER,
    valid_to   INTEGER,
    tx_from    INTEGER NOT NULL,
    tx_to      INTEGER,
    PRIMARY KEY (tenant, scope, revision)
);
