-- C-17 (proposed): durable release of exact response bytes under a sealed authority and ledger fence.
-- Response bytes are retained only until dispatch or voiding; the digest is kept for audit.

CREATE TABLE releases (
    release_id           TEXT    PRIMARY KEY,
    tenant               TEXT    NOT NULL,
    principal_id         TEXT    NOT NULL,
    lineage_id           TEXT    NOT NULL,
    data_epoch           INTEGER NOT NULL,
    policy_epoch         INTEGER NOT NULL,
    coverage_generation  INTEGER NOT NULL,
    mapping_generation   INTEGER NOT NULL,
    authority_digest     TEXT    NOT NULL,
    request_digest       TEXT    NOT NULL,
    response_sha256      TEXT    NOT NULL,
    response             BLOB,
    sealed_epoch         INTEGER NOT NULL,
    sealed_at_us         INTEGER NOT NULL,
    dispatch_deadline_us INTEGER NOT NULL,
    state                TEXT    NOT NULL CHECK (state IN ('sealed', 'dispatching', 'dispatched', 'voided')),
    attempts             INTEGER NOT NULL DEFAULT 0,
    void_reason          TEXT,
    finished_at_us       INTEGER,
    CHECK (state IN ('dispatched', 'voided') OR response IS NOT NULL)
);

CREATE INDEX ix_releases_open ON releases (state, dispatch_deadline_us);

-- The ledger lineage a projection was built from; a restore (new lineage) forces a rebuild.
ALTER TABLE projection_state ADD COLUMN lineage_id TEXT;
