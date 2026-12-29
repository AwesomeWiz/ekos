-- Q-C1 / C-02 (Arnold, FI-1 corrective): source-qualified partition identity.
--
-- Before 0009 a partition was identified by (tenant, relation, partition_key) alone, so two source
-- instances (or two scopes of one instance) could not both register the same partition key: two
-- repositories could not both own the relation-wide '*' partition, and two Jira instances could not both
-- own an identical native project id. Coverage certificates were looked up by the same tenant-wide key,
-- so one instance's relation-wide certificate could certify another instance's partition.
--
-- A partition is now identified by (tenant, source_instance, scope_id, relation, partition_key).
-- '*' and '<unscoped>' are keys WITHIN one scope, never tenant-wide. Existing rows keep their values:
-- the rebuild is additive and lossless (every pre-0009 row was already unique under the wider key).

CREATE TABLE scope_partitions_0009 (
    tenant           TEXT    NOT NULL,
    source_instance  TEXT    NOT NULL,
    scope_id         TEXT    NOT NULL,
    relation         TEXT    NOT NULL,
    partition_key    TEXT    NOT NULL,
    registered_epoch INTEGER,
    PRIMARY KEY (tenant, source_instance, scope_id, relation, partition_key)
);
INSERT INTO scope_partitions_0009 (tenant, source_instance, scope_id, relation, partition_key, registered_epoch)
    SELECT tenant, source_instance, scope_id, relation, partition_key, registered_epoch FROM scope_partitions;
DROP TABLE scope_partitions;
ALTER TABLE scope_partitions_0009 RENAME TO scope_partitions;
CREATE INDEX ix_scope_partitions_key ON scope_partitions (tenant, relation, partition_key);
CREATE INDEX ix_scope_partitions_instance ON scope_partitions (tenant, relation, source_instance);

-- Certificates are read per issuing scope. A NULL source_instance remains a direct claim (restore or
-- fixture load) and is only ever compared with other direct claims.
CREATE INDEX ix_coverage_scope ON coverage (tenant, relation, source_instance, scope_id, partition_key);

-- C-02 cross-instance identity: the source instance that publishes each connector-written fact. A fact id
-- is immutable within its instance; another instance delivering the same fact id is refused, never
-- coalesced (identical bytes included). Facts written by restore or fixture load have no row.
CREATE TABLE fact_owners (
    tenant          TEXT    NOT NULL,
    fact_id         TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    first_epoch     INTEGER NOT NULL,
    PRIMARY KEY (tenant, fact_id)
);
-- Backfill only unambiguous history: a fact observed from exactly one instance (0008 observations; change
-- events do not record fact ids). Facts without a row keep the pre-0009 behaviour until a connector writes them.
INSERT INTO fact_owners (tenant, fact_id, source_instance, first_epoch)
    SELECT tenant, fact_id, MIN(source_instance), 0 FROM source_observations
    GROUP BY tenant, fact_id HAVING COUNT(DISTINCT source_instance) = 1;
