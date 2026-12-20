# Revocation and incomplete coverage

| Transition | Expected durable outcome | Regression evidence |
|---|---|---|
| Effective grant, withdrawal, regrant | Three distinct journal generations. Replaying the first observation returns its original receipt without restoring its policy. | `test_enterprise_acl.py::test_reconcile_provider`, `test_guarded_release.py::test_publication` |
| Group membership withdrawal or explicit restriction | Group expansion reproduces every effective matrix cell. A withdrawn member loses the inherited grant. | `test_controlled_acl_sync.py::test_effective_matrix` |
| Outage, partial page or ambiguous account | No eligible pin for the affected scope. Incomplete coverage cannot produce an exact empty result. | Provider singleton, frozen matrix, overlap and exact-empty tests |
| Previous job completes late or lineage changes before first publication | Fence/lineage mismatch rejects the write, including on a tenant with no previous policy epoch. | Competing writer, stale completion and first-sync rotation tests |
| Revocation during evaluation or before sealing | Reacquisition or C-17 writer fence withholds, without disclosing the public payload. | `test_durable_fresh.py::test_revocation_during_evaluation_and_dispatch` and `test_revocation_after_b0_prevents_sealing` |
| Withdrawal after seal, before claim | Recipient-bound claim reconstructs current authority and rejects the old bytes. | Authenticated application fixture and document withdrawal tests |
| Worker failure after claim | Pending bytes require abandonment handling. Recovery voids ambiguous claims. | Multiprocess probes in `test_release.py` and `test_guarded_release.py` |
| Backup restoration or authority replacement | Prior certificate fails even if counters or permissions recur. Fresh publication is required. | `test_old_receipt_withheld_after_policy_rotation_and_backup_restore` |
| Certificate deadline or future-valid fact transition without a write | Claim refuses expired evidence. NOW requires a trusted next change over the whole predicate. | `test_partition_and_time` and `test_clock_only_future_inclusion_and_exclusion` |

A provider change becomes enforceable in the ledger at withdrawal commit or certificate expiry. Cross-store application revocation, provider propagation delay and post-claim transmission remain external to this local guarantee.
