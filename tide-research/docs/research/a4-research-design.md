# R1 · Algorithm A4 research design

**Status: design only, 11 December 2026.** Full M1 and AT01 are open. The four-template fresh evaluator passed 94 synthetic checkpoint comparisons. The real ledger, pinned policy and independent oracle lanes await team components. [M1.5 readiness](../m1-5-at01-readiness.md) · [Acceptance checklist](../m1-acceptance.md)

## Authoritative definition

The TIDE research specification governs exact-query behavior. Its §8.4 defines a workload-aware heuristic for deciding whether a complete evidence bundle should use limited materialization space. The relevant system is **T1**, guarded lazy repair from T0 plus A4. An evidence bundle contains the exact result, complete authorized derivations, completeness status, guards, compile and last-validated epochs, policy epoch and temporal expiry. The unit of reuse is a canonical principal-scoped request, including its template, parameters and temporal selectors. The proposed shared key also separates template ID/version from mapping identity and keeps current policy independently validated. Statistics may be grouped by template, while serving eligibility remains principal- and snapshot-specific. [TIDE v1.0 §6.2–6.3, §8.4, §13.1](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [Shared contracts C-13–C-17](../tide-shared-contracts-proposed-v1.md)

| Aspect | What the specification establishes |
| --- | --- |
| Problem | Save end-to-end computational work on repeated exact structured queries while accounting for evidence construction, validation, repair and space. An eligible repeated query can still cost more to serve from a materialized bundle. |
| Inputs | Horizon $W$, query frequency $\lambda_q$, guard-affecting update rate $\lambda_u$, expected hit fraction $h$, fresh cost $C_f$, validated reuse cost $C_h$, repair cost $C_r$, initial materialization cost $C_b$, materialized size $m$, storage penalty $\mu$, and fixed total byte budget. Estimate the statistics with a training-seeded, per-template EWMA. |
| Outputs and choices | An estimated score for a bundle, an opportunity to admit a positive-score eligible bundle within budget, and eviction priority based on lowest estimated benefit per byte. Bypass can still serve the fresh exact result, subject to A3. The specification provides no single persistence API signature. |
| Objective | $\operatorname{Benefit}(E,W)=W\lambda_q h(C_f-C_h)-W\lambda_u C_r-C_b-\mu m$. Use consistent CPU-time or calibrated cost units. For lazy repair measure repair frequency rather than charging a recompile for every dirtying event. Count miss and repair work once. |
| Constraints | The byte budget is hard. A1 requires complete provenance and guards even for empty results. Materialization must preserve I1–I7. No cross-principal reuse in v0.1. Exact witnesses cannot be truncated to fit. Authorized scope, time and freshness checks constrain serving separately from admission. |
| Controls | Start with LRU and always-cache as controls. Compare T1 to guarded lazy T0 and controls under the same evidence and authorized workload. B0 measures fresh execution. The independent oracle is a separate correctness reference. |
| Acceptance | TIDE §10 transition cases and randomized differential checks must establish the underlying exact path. H4 tests whether cost-aware admission reduces wasted compilation under frequent updates at equivalent quality and budget. §13.3 proposes a held-out recurring-workload gate of at least 20% lower total CPU for TIDE, zero oracle mismatches and zero observed unauthorized releases under a fixed budget. Treat this as a preliminary system target. T1’s marginal contribution requires a separate T1-versus-T0 comparison. |

TIDE §8.1 gives the enclosing compile pseudocode and §8.4 gives the scoring rule. The following restates their decision boundary for discussion.

```text
Acquire A1's certified and authorized read view
Evaluate fresh, retaining all qualifying witnesses
Construct the complete bundle, guards and temporal expiry
Consider installation only if the bundle fits and its estimated A4 benefit is positive
For replacement, rank resident bundles by estimated benefit per byte, lowest first
Publish admitted evidence through the atomic store boundary
Return the certified answer through A3, including on an installation bypass
```

The detailed mechanics of victim selection at a full budget, ties, score refresh, and install conflicts remain to be specified. Keep a physical unit of work under the store owner and pass A1 a pinned view. A3 seals the result under current policy. A2 must persist source changes and affected-state changes atomically. A4 supplies economic advice. It grants no authorization and establishes no freshness. [TIDE v1.0 §7–8](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx) · [M1.5 transaction proposal](../m1-5-transaction-and-policy.md)

## Open decisions and study extensions

| Decision | R1 recommendation for approval |
| --- | --- |
| Horizon, EWMA, warm-up and cold start | Publish training and held-out seeds, window units and update cadence. Estimate conditional costs by path. Keep zero-exposure cells distinguishable from zero cost. Match warm-start charges across variants. Choose $W$, $\alpha$, $\mu$ and initial evidence eligibility using tuning data only. |
| Estimator scope | Preserve per-template EWMA as the reference. Compare a key-aware or scoped-frequency allocation only as a labeled extension. A popular template can contain thousands of cold keys. Budget estimator metadata and keep it internal. |
| Victim policy and accounting | Fix deterministic tie-breaking, eviction timing and what happens when the victim set consumes more expected value than the candidate. Record a reference control and version any regret or hysteresis variants separately. Count metadata and posting bytes. Avoid tuning on a trace used for final claims. |
| Penalty and repair accounting | Keep the specified score as the primary definition. Validate it against an independent event ledger. Test an explicit failed-attempt and maintenance-cost correction as an ablation. Fix the charge for reused fresh work before comparing policies. |
| Compression and additional controls | First compare flat, complete witnesses. Lossless atom interning and factorized provenance need separate equivalence and budget studies. Treat offline subset selection and dynamic clairvoyant replay as analytical controls with distinct assumptions. |

Alen’s r2 draft at commit `01c79be002482911584753aad4b7839f8724b19b` leaves the byte budget (O-9), interim admission control (O-10) and A1/A2/A3 transaction and install interfaces (O-13/O-21) open. The reconciliation also leaves O-23 policy and dispatch approval pending. The M1.5 proposal separates execution limits from retained storage. A storage rejection can preserve an exact fresh answer. An evaluation that exhausts a future hard limit before completing proofs must fail without publishing partial results. Numerical budgets require the experiment owners’ approval and incompatible shared-contract or query changes require all four team members’ approval. [r2 review](../tide-architecture-review-r2.md) · [Approval register](../m1-5-approval-register.md) · [Budget and policy proposal](../m1-5-transaction-and-policy.md)

## Dependencies and decision gate

- **Abhishikth** owns A4 research, the cost model, the B0 reference and policy-selection proposals. **Alen** owns A1 evidence generation, the independent oracle and benchmark design. The oracle and comparator must agree on rows, counts and complete evidence before a speedup can count.
- **Arnold** owns the authoritative ledger, snapshot/coverage and future A2 maintenance and atomic installation. Measure candidate sizes, dependency postings, physical storage and event costs with his adapter. **Antony** owns current policy, A3 and dispatch authorization. Establish the policy and temporal fences and safe capacity/outage reporting before serving reused evidence.
- The master places A4 variants in its M2 workstream. TIDE’s detailed roadmap places the strongest admission evaluation in M4, after the guarded prototype and benchmark. Reconcile the schedule explicitly. Start implementation only after full M1 and the fresh AT01 prerequisites are accepted, the team approves the scoped interfaces and M2, and the later guarded path has an agreed independent differential plan. Enable guarded-execution experiments only with I1–I7 evidence, including stale-hit checks. [Phase 2 master §4, §16–18](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [TIDE §14](../../../docs/phase%202/TIDE_Technical_Research_Specification_v1.0.docx)

## Research documents

- [Mathematical formulation, policy alternatives and complexity](a4-mathematical-formulation.md)
- [Cost accounting and worked request ledger](a4-cost-model.md)
- [Related work and baseline implications](a4-related-work.md)
- [Correctness obligations and witness representation](a4-correctness-obligations.md)
- [Experiment protocol and falsifiable hypotheses](a4-experiment-protocol.md)
- [Separate adaptive retrieval research notes](adaptive-retrieval-research-notes.md)
