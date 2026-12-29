-- C-02 follow-up to 0009 (Arnold): per-scope fact assertions.
--
-- 0009 lets several scopes of one source instance own the same whole-relation ('*') partition, e.g. two
-- repositories of one GitHub instance both owning commit_with_author/* and author/*. A scope's
-- reconciliation must then reach only the facts that scope asserted: another repository's commits are not
-- "missing from this snapshot". A fact asserted by several scopes of one instance (a shared author account)
-- is closed only when no scope asserts it any more.
--
-- Facts written before 0010 have no assertion rows and keep the pre-0010 behaviour until a scope writes them.

CREATE TABLE fact_assertions (
    tenant          TEXT    NOT NULL,
    fact_id         TEXT    NOT NULL,
    source_instance TEXT    NOT NULL,
    scope_id        TEXT    NOT NULL,
    since_epoch     INTEGER NOT NULL,
    PRIMARY KEY (tenant, fact_id, source_instance, scope_id)
);
CREATE INDEX ix_fact_assertions_scope ON fact_assertions (tenant, source_instance, scope_id);
