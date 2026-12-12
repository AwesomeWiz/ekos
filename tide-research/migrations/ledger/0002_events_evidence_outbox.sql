-- Schema revision 2: source scopes, change events, evidence + indexes (A2), policy log, outbox.
-- Proposal r1 §2.4–§2.9; contracts C-09, C-10, C-11, C-13, C-16.

-- A connector scope and the coverage partitions it certifies.
CREATE TABLE source_scopes (
    tenant          TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    scope_id        TEXT    NOT NULL,
    status          TEXT    NOT NULL CHECK (status IN ('complete', 'gap', 'unknown_change')),
    last_sequence   INTEGER NOT NULL DEFAULT 0,
    gap_reason      TEXT,
    updated_epoch   INTEGER NOT NULL,
    PRIMARY KEY (tenant, source_instance, scope_id)
);

CREATE TABLE scope_partitions (
    tenant          TEXT NOT NULL,
    source_instance TEXT NOT NULL,
    scope_id        TEXT NOT NULL,
    relation        TEXT NOT NULL,
    partition_key   TEXT NOT NULL,
    PRIMARY KEY (tenant, relation, partition_key)     -- one scope certifies a partition
);

-- Every received change event (applied, duplicate-free by (tenant, event_id)).
CREATE TABLE change_events (
    tenant          TEXT    NOT NULL,
    event_id        TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    source_scope    TEXT    NOT NULL,
    source_sequence INTEGER NOT NULL,
    operation       TEXT    NOT NULL,
    disposition     TEXT    NOT NULL CHECK (disposition IN ('applied', 'applied_after_gap', 'late_not_applied',
                                                            'unknown_change')),
    payload_hash    TEXT    NOT NULL,
    committed_epoch INTEGER NOT NULL,
    dirty_count     INTEGER NOT NULL,
    PRIMARY KEY (tenant, event_id)
);

-- Materialised evidence (C-13). state READY or DIRTY only; content owned by A1.
CREATE TABLE evidence (
    tenant              TEXT    NOT NULL,
    evidence_id         TEXT    NOT NULL,
    canonical_key       TEXT    NOT NULL,
    state               TEXT    NOT NULL CHECK (state IN ('READY', 'DIRTY')),
    result              TEXT    NOT NULL,
    compile_epoch       INTEGER NOT NULL,
    policy_epoch        INTEGER NOT NULL,
    coverage_generation INTEGER NOT NULL,
    mapping_generation  INTEGER NOT NULL,
    size_bytes          INTEGER NOT NULL,
    PRIMARY KEY (tenant, evidence_id),
    UNIQUE (tenant, canonical_key)
);

CREATE TABLE witnesses (
    tenant      TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    row_id      TEXT NOT NULL,
    witness_id  TEXT NOT NULL,
    fact_id     TEXT NOT NULL,
    version     TEXT NOT NULL
);
CREATE INDEX ix_witnesses_evidence ON witnesses (tenant, evidence_id);

-- Record dependency index (C-10).
CREATE TABLE record_dependencies (
    tenant      TEXT NOT NULL,
    fact_id     TEXT NOT NULL,
    version     TEXT NOT NULL,
    evidence_id TEXT NOT NULL
);
CREATE INDEX ix_record_dependencies_lookup ON record_dependencies (tenant, fact_id, version);
CREATE INDEX ix_record_dependencies_evidence ON record_dependencies (tenant, evidence_id);

-- Predicate guard index (C-09). key_value: exact canonical value, '*' (wildcard) or '<unscoped>'.
CREATE TABLE predicate_guards (
    tenant      TEXT NOT NULL,
    relation    TEXT NOT NULL,
    key_kind    TEXT NOT NULL,
    key_value   TEXT NOT NULL,
    evidence_id TEXT NOT NULL
);
CREATE INDEX ix_predicate_guards_lookup ON predicate_guards (tenant, relation, key_kind, key_value);
CREATE INDEX ix_predicate_guards_evidence ON predicate_guards (tenant, evidence_id);

-- Why evidence became DIRTY (internal research log, never user-facing).
CREATE TABLE invalidations (
    invalidation_id INTEGER PRIMARY KEY,
    epoch           INTEGER NOT NULL,
    tenant          TEXT    NOT NULL,
    evidence_id     TEXT    NOT NULL,
    reason          TEXT    NOT NULL,
    detail          TEXT    NOT NULL
);

-- Policy transitions persisted atomically with the tenant policy epoch (semantics owned by A3/Antony).
CREATE TABLE policy_changes (
    tenant       TEXT    NOT NULL,
    change_id    TEXT    NOT NULL,
    policy_epoch INTEGER NOT NULL,
    commit_epoch INTEGER NOT NULL,
    payload_hash TEXT    NOT NULL,
    payload      TEXT    NOT NULL,
    PRIMARY KEY (tenant, change_id)
);

-- Transactional outbox and per-projection progress (R02).
CREATE TABLE outbox (
    seq     INTEGER PRIMARY KEY,
    epoch   INTEGER NOT NULL,
    tenant  TEXT    NOT NULL,
    topic   TEXT    NOT NULL,
    payload TEXT    NOT NULL
);

CREATE TABLE projection_state (
    projection   TEXT    PRIMARY KEY,
    last_seq     INTEGER NOT NULL DEFAULT 0,
    last_epoch   INTEGER NOT NULL DEFAULT 0,
    failures     INTEGER NOT NULL DEFAULT 0,
    last_error   TEXT
);

CREATE TABLE delivery_attempts (
    projection TEXT    NOT NULL,
    seq        INTEGER NOT NULL,
    attempts   INTEGER NOT NULL,
    last_error TEXT    NOT NULL,
    PRIMARY KEY (projection, seq)
);

-- Messages a projection gave up on after its retry limit; skipped by fetch, kept for operators.
CREATE TABLE dead_letters (
    projection TEXT    NOT NULL,
    seq        INTEGER NOT NULL,
    error      TEXT    NOT NULL,
    attempts   INTEGER NOT NULL,
    PRIMARY KEY (projection, seq)
);
