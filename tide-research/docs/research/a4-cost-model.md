# A4 cost accounting

Measure CPU in milliseconds across processes that perform work for a replay. Record wall latency, storage and peak memory separately. Use the fresh B0 path over an identical trace as the counterfactual, with the same authorization, witness completeness, temporal evaluation point and response format. Run the independent oracle outside the timed paths. The score is a forecast for a stated horizon. The ledger below is an observation of completed and failed work. [Specified score and units](a4-mathematical-formulation.md) · [Experiment protocol](a4-experiment-protocol.md)

## Exclusive measurement boundaries

| Phase | Start, stop and attribution |
| --- | --- |
| Shared request work | Parse and type the request, obtain the certified snapshot and policy context, and perform work common to both branches. Record actual retries or repins. Shared work stays with the request once even if a reuse attempt falls back. |
| Fresh evaluation | Read authorized inputs, perform joins, filter intervals, form distinct rows or counts, enumerate all qualifying witnesses, assemble provenance, canonicalize output and finish required authorization checks. Split query-body work from shared setup or dispatch in the ledger. Full B0 includes all request work. |
| A4 admission | Size the candidate or compute a conservative estimate, read and update statistics, calculate the score, check capacity and select victims. Account for work on bypasses and rejected admissions. Attribute periodic estimator refresh outside a request to background. |
| Evidence construction | Charge extra work required to persist a complete immutable bundle, including copying, encoding and stamping. Witness work already needed for the fresh exact response stays in fresh evaluation. Additional materialization-only enumeration, if any, belongs here. |
| Dependency indexing and install | Compute guard registrations, write forward and reverse postings, serialize metadata, check fences and publish. Failed installs and rollback cleanup consume CPU too. Count shared posting writes once. |
| Probe and guard validation | Look up the canonical key and test eligibility against view identity, clean state, coverage, expiry, mapping and temporal selectors. Record the first failure and all work already incurred. A missing entry pays lookup cost. |
| Policy revalidation | Pin or verify current policy and epoch, check witness authorization when required by A3, and seal the dispatch context. Charge result-specific checks to the path that performed them. Common dispatch work appears once. A rejected validation can incur witness scans or decoding before falling back. |
| Materialized query execution | For an eligible entry, decode or expand complete evidence, produce canonical rows or counts and witnesses, and serialize the response. A successful hit includes lookup, eligibility checks and all validation needed for authorized dispatch. |
| Invalidation | Charge mutation matching of old and new scopes, postings traversal, affected-entry deduplication, dirty marks, fences and invalidation log writes to the triggering event. Separate the underlying write and ordinary indexes measured in both methods. Avoid charging repeated dirty marks as repeated rebuilds. |
| Maintenance and recalculation | Charge a separate repair job its full evaluation, construction and install work. When a lazy repair uses the fresh evaluation that already serves the miss, charge only the extra encoding, registration and publication to repair. If the path actually runs a second evaluation, charge that separate work in full. |
| Eviction | Charge unlinking the bundle and postings, reclaiming space and cleanup to the triggering request, update or background event. Future lost reuse appears as later misses. Any forecast opportunity charge belongs in a separate policy model. |

Every exclusive leaf has one owner, with request, update or background event ID. For parallel tasks sum task CPU. For wall time measure one elapsed interval per request or update including waits, with a separate lock/wait field if available. Avoid summing nested spans and CPU on overlapping owners. Attribute shared object bytes once globally. Any per-bundle allocation of shared posting bytes or work must reconcile to that total. Charge initialization, evidence seeding and final scheduled work through a fixed drain boundary. Report uncancelled or queued work at that boundary. [Transaction proposal](../m1-5-transaction-and-policy.md)

## Ledger and forecasts

For each method record

$$
C_{\mathrm{trace}}=C_{\mathrm{init}}+\sum_q C_{\mathrm{request},q}
 +\sum_u C_{\mathrm{event},u}+C_{\mathrm{background}}.
$$

Initialize the source identically or charge the same initial source state to both. A request is credited as a hit only if validated evidence served the final response. Separate empty probes, rejected reuse attempts that fall back, straight-to-fresh bypasses, in-line repairs, and outcomes that fail to dispatch. Further segment final outcomes by status to prevent fast abstentions or denied results from being counted as successful savings when the reference returned an exact result. An in-line repair is an additional event label on its request, so its incremental work is counted only once.

An audit against B0 can reconstruct the difference from validated hit savings minus empty probe work, rejected attempt work, extra initialization, build, invalidation, repair, eviction and scoring. Include differences in fresh, shared or source-write work as a measured residual when those paths do different work. This reconstruction must equal the difference between trace totals within instrumentation precision. Absolute storage penalty belongs to forecast utility and is excluded from measured CPU. Track accounted retained bytes at atomic publication and reclamation. Log transient old/new overlap, partial encoding, process RSS and peak allocation separately.

The specified first-order forecast charges expected repair work via $W\lambda_r C_r$ for lazy repair. Record observed repair starts, completions, failures and costs, plus the independently observed guard-affecting event rate. A proposed forecast ablation can explicitly subtract expected miss probes, rejected validation, incremental invalidation and estimator work. Use disjoint rates and cost boundaries. If $C_h$ includes common lookup on hits, its cost does not cover probes on misses. Charge initial admission construction once and separate it from later repairs. Publish estimator source, temporal exposure, policy, window, sample count and phase units. Costs on resident hits or successful repairs alone may underrepresent failed attempts and unseen candidates. Use separate training or matched replay samples for a fresh counterfactual conditioned on the same candidate class.

For the ablation, let $p_0,p_x$ be fractions of matching requests that pay an empty probe or pay a failed validation before fresh evaluation. They are disjoint from each other and from $h$. Let $d_0,d_x$ be average extra CPU ms for the two miss paths. One forecast to test is

$$
B_{\mathrm{adjusted}}=B_{\mathrm{lazy}}
-W\lambda_q(p_0d_0+p_xd_x)
-W\lambda_u C_{\mathrm{dirty}}-\widehat C_{\mathrm{other}}.
$$

Here $B_{\mathrm{lazy}}$ uses the specified score with the observed repair frequency, $C_{\mathrm{dirty}}$ is incremental maintenance CPU per guard-affecting event before any repair, and $\widehat C_{\mathrm{other}}$ forecasts other separately measured overheads over the horizon. Use an appropriate event rate or trace-level attribution for guard lookups that match nothing, and allocate shared work once. If a cost is already inside $C_b$, $C_h$ or $C_r$, omit it from the additional terms. Eviction cleanup can be an additional CPU charge. The competing value of displaced residents is a separate economic comparison. [Decision variants](a4-mathematical-formulation.md)

## Worked example

Assume a 1,000-second window with 0.2 matching requests/second, 50% validated hits, 18 ms fresh per request and 5 ms validated reuse. Suppose there are four expected repairs, each 50 CPU ms, a one-time 120 ms marginal build and 400 KiB of evidence charged at a horizon price of 0.1 ms/KiB. A4 predicts $100(18-5)-4(50)-120-40=940$ CPU-equivalent ms. Break-even is $360/[200(18-5)]\approx 13.85\%$ validated hits. With 30 repairs and everything else fixed, the prediction is $-360$ ms. The example holds hit fraction fixed to isolate the cost of repair.

In an illustrative observed ledger with the same 200 requests, 100 hits save 1,300 ms. Twenty failed reuse attempts add 40 ms to their fresh fallback, while 80 empty probes add 80 ms. Initial build takes 120 ms, four separately executed repairs take 200 ms, and additional invalidation, eviction and scoring take 12, 6 and 10 ms respectively. The net CPU savings are 832 ms. B0 took 3,600 ms and total T1 CPU is 2,768 ms. Applying the 40 ms storage charge produces utility of 792 CPU-equivalent ms. All numbers are hypothetical. In a trace where the four repairs share fresh miss work, substitute their actual marginal repair cost for the 200 ms.
