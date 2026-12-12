-- Membership reads select issue rows by project (k2) or by time basis (measured in bench/bench_ledger.py).
CREATE INDEX ix_fact_versions_basis ON fact_versions (tenant, relation, time_basis);
