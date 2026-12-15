-- C-17 amendments reviewed by Antony (15 December 2026): an independent policy authority lineage,
-- a durable authority record per release, exclusive dispatch claims and an optional evidence binding.
-- Additive only.

-- The policy authority lineage, independent of the data lineage (ledger_meta.lineage_id). A backup
-- restore rotates both; Maintenance.rotate_policy_lineage rotates only this one.
CREATE TABLE policy_authority (
    singleton         INTEGER PRIMARY KEY CHECK (singleton = 1),
    policy_lineage_id TEXT    NOT NULL,
    rotated_epoch     INTEGER NOT NULL DEFAULT 0,
    reason            TEXT
);
-- Existing ledgers get a lineage now; a new ledger gets one when Ledger() creates its meta row.
INSERT INTO policy_authority (singleton, policy_lineage_id)
    SELECT 1, 'policy:' || lower(hex(randomblob(16))) WHERE EXISTS (SELECT 1 FROM ledger_meta);

-- Durable authority record: everything needed to reconstruct the binding on recovery.
ALTER TABLE releases ADD COLUMN policy_lineage_id TEXT;
ALTER TABLE releases ADD COLUMN scope TEXT;                  -- canonical JSON array of the effective scope
ALTER TABLE releases ADD COLUMN acl_certification TEXT;      -- committed ACL observations the authority relied on
ALTER TABLE releases ADD COLUMN resolver_generation INTEGER; -- supplementary validation metadata, not identity
-- Exclusive dispatch claim and the separate dispatch decision.
ALTER TABLE releases ADD COLUMN claim_token TEXT;
ALTER TABLE releases ADD COLUMN claimed_at_us INTEGER;
ALTER TABLE releases ADD COLUMN dispatch_policy_epoch INTEGER;
-- Optional: the A2 evidence entry the response was produced from (certified equivalence at dispatch).
ALTER TABLE releases ADD COLUMN evidence_key TEXT;
