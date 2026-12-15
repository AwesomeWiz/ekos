-- Phase 2 closure (Arnold): valid-time-qualified certificates, durable event rejections, move audit,
-- coverage dependencies of stored evidence, lineage-bound evidence and release attempts.

-- Registry v1 certificate binding. NULL valid bounds mean unbounded (the pre-0006 meaning); a NULL
-- source_instance marks a direct claim (restore or fixture load) that no connector scope owns.
ALTER TABLE coverage ADD COLUMN valid_from INTEGER;        -- µs UTC, inclusive
ALTER TABLE coverage ADD COLUMN valid_to INTEGER;          -- µs UTC, exclusive
ALTER TABLE coverage ADD COLUMN source_instance TEXT;
ALTER TABLE coverage ADD COLUMN scope_id TEXT;
ALTER TABLE coverage ADD COLUMN generation INTEGER;        -- reconciliation generation of the scope
ALTER TABLE coverage ADD COLUMN watermark INTEGER;         -- source sequence applied through

ALTER TABLE source_scopes ADD COLUMN generation INTEGER NOT NULL DEFAULT 0;
ALTER TABLE source_scopes ADD COLUMN valid_from INTEGER;
ALTER TABLE source_scopes ADD COLUMN valid_to INTEGER;

-- When a partition joined the move frontier of its source instance (NULL: before 0006, treated as 0).
ALTER TABLE scope_partitions ADD COLUMN registered_epoch INTEGER;

-- Events that could not be applied are never silently lost: each rejection is durable and its scope
-- is decertified in the same unit. A later successful delivery of the same event_id supersedes it.
CREATE TABLE event_rejections (
    tenant          TEXT    NOT NULL,
    event_id        TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    source_scope    TEXT    NOT NULL,
    source_sequence INTEGER NOT NULL,
    operation       TEXT    NOT NULL,
    fact_id         TEXT    NOT NULL,
    payload_hash    TEXT    NOT NULL,
    reason          TEXT    NOT NULL,
    attempts        INTEGER NOT NULL DEFAULT 1,
    first_epoch     INTEGER NOT NULL,
    last_epoch      INTEGER NOT NULL,
    PRIMARY KEY (tenant, event_id)
);

-- Cross-partition history changes: moves with complete images, history withdrawn without a
-- replacement, and facts confirmed to have left a scope during reconciliation.
CREATE TABLE move_audit (
    audit_id          INTEGER PRIMARY KEY,
    tenant            TEXT    NOT NULL,
    epoch             INTEGER NOT NULL,
    fact_id           TEXT    NOT NULL,
    kind              TEXT    NOT NULL CHECK (kind IN ('moved', 'withdrawn', 'moved_out')),
    relation          TEXT    NOT NULL,
    from_partition    TEXT,
    to_partition      TEXT,
    valid_from        INTEGER,
    valid_to          INTEGER,
    reporting_scope   TEXT    NOT NULL,
    decertified_scope TEXT
);
CREATE INDEX ix_move_audit_fact ON move_audit (tenant, fact_id);

-- Partitions whose certificates an evidence entry relied on (A1 coverage dependencies). Losing
-- coverage on one of them dirties the entry explicitly, in addition to the generation stamp.
CREATE TABLE coverage_dependencies (
    tenant        TEXT NOT NULL,
    relation      TEXT NOT NULL,
    partition_key TEXT NOT NULL,
    evidence_id   TEXT NOT NULL,
    PRIMARY KEY (tenant, relation, partition_key, evidence_id)
);

-- Evidence is bound to the lineage it was computed in; a restore never reopens it.
ALTER TABLE evidence ADD COLUMN lineage_id TEXT;
ALTER TABLE evidence ADD COLUMN expires_at INTEGER;        -- µs UTC: first possible relevant VT change

-- C-17: one decision key may be released again only after an earlier attempt was voided.
ALTER TABLE releases ADD COLUMN decision_key TEXT;
ALTER TABLE releases ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1;
CREATE INDEX ix_releases_decision ON releases (decision_key, attempt);
