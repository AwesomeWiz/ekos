-- Phase 2 certified temporal ingestion (Arnold): source observation order, tombstones, record
-- locators, continuous observation windows and transaction-time-versioned freshness.

-- Fetch tickets. A connector takes a ticket BEFORE it reads the source; a later ticket therefore
-- names a later (or equal) source state. Strictly increasing across the ledger.
CREATE TABLE source_observation_tickets (
    ticket          INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant          TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    scope_id        TEXT    NOT NULL,
    purpose         TEXT    NOT NULL,      -- 'changes' | 'listing' | 'refresh'
    issued_at_us    INTEGER NOT NULL       -- connector clock when the read started (µs UTC)
);

-- The newest observation applied for each source record. A delivery observed under an older ticket
-- is never applied over it (out-of-order protection), and a deletion keeps its row as a tombstone,
-- so an older upsert cannot resurrect the record. ``locator`` is the adapter's address for
-- re-fetching the record (e.g. a GitHub issue number), used to classify vanished records.
CREATE TABLE source_observations (
    tenant          TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    fact_id         TEXT    NOT NULL,
    observation     INTEGER NOT NULL,
    deleted         INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1)),
    locator         TEXT,
    updated_epoch   INTEGER NOT NULL,
    PRIMARY KEY (tenant, source_instance, fact_id)
);

-- Start of the scope's current continuous observation period (µs UTC): the read start of the first
-- complete listing after the scope was last uncertified. Certificates issued by connector
-- reconciliation never reach below it unless the adapter attests an earlier history_since.
ALTER TABLE source_scopes ADD COLUMN observed_since INTEGER;

-- Freshness: the source time through which a scope's feed is known complete, versioned in
-- transaction time like certificates, but without advancing the coverage generation.
CREATE TABLE scope_freshness (
    tenant          TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    scope_id        TEXT    NOT NULL,
    fresh_through   INTEGER NOT NULL,      -- µs UTC
    tx_from         INTEGER NOT NULL,
    tx_to           INTEGER,
    PRIMARY KEY (tenant, source_instance, scope_id, tx_from)
);
CREATE INDEX ix_scope_freshness_open ON scope_freshness (tenant, source_instance, scope_id, tx_to);

-- A delivery read before the state already applied is recorded as 'stale_not_applied' (never applied,
-- scope unchanged: the newer observation is already in the ledger). SQLite cannot alter a CHECK
-- constraint, so the table is rebuilt with every row copied unchanged.
CREATE TABLE change_events_0008 (
    tenant          TEXT    NOT NULL,
    event_id        TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    source_scope    TEXT    NOT NULL,
    source_sequence INTEGER NOT NULL,
    operation       TEXT    NOT NULL,
    disposition     TEXT    NOT NULL CHECK (disposition IN ('applied', 'applied_after_gap', 'late_not_applied',
                                                            'unknown_change', 'stale_not_applied')),
    payload_hash    TEXT    NOT NULL,
    committed_epoch INTEGER NOT NULL,
    dirty_count     INTEGER NOT NULL,
    PRIMARY KEY (tenant, event_id)
);
INSERT INTO change_events_0008 SELECT tenant, event_id, source_instance, source_scope, source_sequence, operation,
    disposition, payload_hash, committed_epoch, dirty_count FROM change_events;
DROP TABLE change_events;
ALTER TABLE change_events_0008 RENAME TO change_events;
