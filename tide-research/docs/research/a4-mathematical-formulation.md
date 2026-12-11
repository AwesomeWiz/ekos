# A4 mathematical formulation

## From repeated requests to expected savings

Let $E$ be one eligible evidence candidate for a canonical principal, query, and temporal request. Fix a horizon of $W$ seconds and use CPU milliseconds as the cost unit. Forecast $N_q=W\lambda_q$ requests for $E$, with share $h\in[0,1]$ expected to complete as validated reuse. $C_f$ is fresh cost on comparable requests and $C_h$ is the whole validated-hit cost, including evidence and permission checks. A validated hit saves $C_f-C_h$ on average under these assumptions. Subtract the expected maintenance, construction and storage charges to recover §8.4:

$$
B_{\text{spec}}(E,W)
=W\lambda_q h(C_f-C_h)-W\lambda_u C_r-C_b-\mu m.
$$

| Term | Units and interpretation |
| --- | --- |
| $W,\lambda_q,\lambda_u,h$ | seconds, requests/second, guard-affecting events/second, and dimensionless expected validated-hit fraction. An insertion, scope change or policy change can stop reuse even if a lookup found a record. State which events feed each estimate. |
| $C_f,C_h$ | CPU ms/request. Estimate the fresh counterfactual on hit-eligible requests and compare like output and authorization work. A negative difference is possible. |
| $C_r,C_b$ | CPU ms/repair charge and CPU ms/build. $C_b$ is one-time for the initial installation. In the original score the update term charges expected affected-event repair. For lazy repair substitute the observed repair rate $\lambda_r$ as specified, or estimate the conditional repairs per relevant event. Preserve separate dirty-mark/index costs in observed accounting. |
| $m,\mu$ | held bytes and CPU-equivalent ms/byte for this horizon. Sized evidence includes attributable metadata and index postings under an approved accounting rule. $\mu m$ is a utility penalty. Measured CPU totals exclude it. A separate hard byte cap still applies at every instant. |

When $\lambda_q>0$ and $C_f>C_h$, eligibility and capacity aside, the predicted break-even condition is

$$
h > \frac{W\lambda_u C_r+C_b+\mu m}{W\lambda_q(C_f-C_h)}.
$$

If the right side exceeds one, the candidate cannot have positive predicted benefit. If $C_f\le C_h$, savings on validated hits cannot cover a positive cost under these assumptions. The one-time build can be expressed as $C_b/N_q$ ms/request when $N_q>0$, or $C_b/W$ ms/second over the window. Such amortization explains the economics. The event ledger still charges the actual build once. Plus or minus a few expensive resolver requests can dominate a mean, so record paired path samples and uncertainty. [Cost model and examples](a4-cost-model.md)

Inference assumptions matter. Replacing the expectation of a sum by an arrival-rate product and mean hit saving requires stable window forecasts or conditional means over the hit population. If costly queries are more likely to miss, an unconditional $C_f$ misstates savings. If repairs coalesce, $\lambda_u$ is not the actual repair rate. Observe $\lambda_r=N_{\mathrm{repair}}/W$ and the transition causes directly. Repeated invalidations of an already dirty entry need not each cause repair. Track membership changes, policy/coverage invalidation, expiry, capacity eviction and incident failures separately.

As an optional sanity model, suppose the first future request and next invalidating event have independent exponential wait times with rates $\lambda_q$ and $\delta$, with expiry at $d$ seconds. The probability of the first request arriving before both is $\lambda_q(1-e^{-(\lambda_q+\delta)d})/(\lambda_q+\delta)$, from integrating the joint survival over $[0,d)$. This is a one-opportunity probability. Bursts, coalescing, policies, admission and evictions change long-run hit share. The expression is neither the specification’s estimator nor a substitute for trace observations.

## Decision variables and optimization scope

The specification gives a positive-benefit admission test and lowest-benefit-per-byte eviction ranking. An offline comparison can freeze candidate forecasts, assume independent additive benefits and stable sizes, and set $x_i=1$ when candidate $i$ occupies storage for the horizon:

$$
\max_{x\in\{0,1\}^K} \sum_i x_i B_i
\quad \text{subject to } \sum_i x_i m_i\le B_{\text{bytes}},\qquad x_i\le e_i.
$$

Here $e_i$ is hard eligibility under correctness and isolation. A tenant cap can be a second constraint over its candidates. Shared postings, changing sizes, policies or reuse opportunities violate the additive or fixed assumptions. Include attribution and capacity accounting explicitly before comparing methods on those traces. The storage penalty and cap serve different purposes. Treat $\mu$ as an explicit utility cost or shadow-price proposal and report results with $\mu=0$ as a sensitivity control. Do not subtract it a second time from measured CPU.

For arbitrary positive integer sizes and integer candidate benefits this frozen additive subproblem is exactly 0–1 knapsack. Any knapsack item of size $m_i$ and value $v_i$ becomes an eligible candidate with $B_i=v_i$. For the abstract score set $W\lambda_qh=1$, $C_f-C_h=v_i$ and the extra costs to zero. This reduction establishes the standard hardness of the unrestricted abstract selection subproblem. It does not establish that real TIDE workloads can realize every such input. A capacity-quantized dynamic program can give the exact offline answer for small fixed sets. With ceiling-rounded sizes it is exact for that discretization and can be conservative relative to raw bytes.

Density ranking can lose arbitrarily much relative to the frozen optimum under this model. For budget $B\ge2$, one item has size 1 and value 2 and another has size $B$ and value $2B-1$. Greedy density chooses the smaller item first and cannot fit the larger item. The ratio $2/(2B-1)$ tends to zero. A4 uses density to rank residents for eviction. The example concerns an offline density-greedy selection rule, and cautions against assigning an approximation guarantee to this ranking without a proof for the actual policy. Harinarayan et al.’s lattice guarantees and Young’s online file-caching bounds rest on different objectives. [Related work](a4-related-work.md)

In a dynamic replay, $x_{i,t}$ describes admission or retention at step $t$. Only eligibility and budget-safe transitions are possible. Builds, repairs, evictions and attempted validation incur state-dependent costs. Minimize total CPU plus an explicitly priced storage term over the trace. Future events are hidden to online policies. A small clairvoyant simulation can enumerate feasible cache states and transitions under a declared finite trace model. Distinguish it from the static knapsack optimum. Extra information and state assumptions make it an analytical bound or comparator, pending exact correspondence to the real event model. This formulation resembles online caching or resource allocation with timing, maintenance and authorization constraints. No competitive factor is claimed for TIDE.

## Reference decision and estimator

The specification calls for a training-seeded per-template EWMA. A proposed instrumentable formalization for a statistic $z$ observed on credited windows is $\hat z_t=\alpha z_t+(1-\alpha)\hat z_{t-1}$, seeded by $\hat z_0$ from separate training. With variable exposure, smooth event counts and durations before taking a rate. Treat no exposure separately from an observed rate of zero. Estimate $h$ as completed safe hits divided by matching requests under the declared candidate/control policy. Log the counterfactual estimation method for absent candidates so admissions do not look better simply because the estimator observes residents more often. Key-specific allocations of template rates, sparse-key shrinkage, hysteresis and forecast feedback are extensions that need separate labels. Choose $\alpha$, cadence and window on tuning traces.

```text
Read the pinned estimates for the candidate's template
Estimate the specified benefit for the declared window
Reject materialization when eligibility, score or capacity checks fail
If eviction is needed, consider resident entries in ascending estimated benefit per byte
Hand any proposed replacement and its view fence to the atomic installation boundary
Record decision inputs, rejected attempts, and actual charges for later evaluation
```

Tie-breaking, scoring before versus after some build work, and comparing the benefit of the candidate with the full victim set require team approval. A candidate-local score overlooks the future value destroyed by multiple evictions. A planned extra ablation can require $B_{\mathrm{candidate}}>\sum_{j\in\mathrm{victims}} B_j+\text{eviction overhead}$ on the same horizon, with existing build sunk costs excluded consistently when comparing remaining values. Keep it separate from the primary specified score.

## Candidate policies under shifting workloads

Hold eligibility, witnesses, accounting and byte caps constant for all safe policies. Admission decides whether to keep a new result. Eviction decides which resident entry gives up bytes. LRU and LFU need a separate admission rule for a reproducible experiment.

| Candidate | Mechanism | Strong or weak regimes and interpretation |
| --- | --- | --- |
| B0 no materialization | Fresh reads only | Strong with low repetition, cheap exact queries, high ACL/update churn or cold bursts. It pays each repeated fresh cost and has no reuse-path overhead. |
| Bounded always materialize | Attempt to admit every eligible complete candidate, with fixed victim rule and cap | Useful upper-aggression control for a small hot set. Cold streams, version churn and oversized evidence waste builds or repeatedly displace residents. Define fallback when full. |
| Frequency threshold | Admit after a recent request count reaches $k$ | Filters one-offs and amortizes builds for stable repeaters. Short bursts can end just as threshold is reached. Popular large or update-hot evidence may still be uneconomic. Separate the threshold from the victim policy. |
| LRU | Recency eviction, paired with the same admission convention | Reacts to hot-set shifts and bursts. Long scans can flush a stable hot set. Ignores size and repair in victim ranking. Cap can force multiple evictions. |
| LFU | Frequency eviction, with explicitly stated aging and cold-start rules | Useful under stationary skew. Lifetime counters retain old popularity after a shift. Aging trades historical precision for recovery. Frequency alone ignores recomputation, validation and evidence bytes. |
| Cost-aware admission | Estimate request savings less build and selected maintenance costs | Can find low-hit but expensive-to-recompute entries. Estimation overhead and bias can dominate short horizons. Requires measuring failed attempts and cheap hits with matching authorization. |
| Benefit-per-byte | Rank by estimated net savings per retained byte | Useful under tight heterogeneous budgets. A dense small request can displace more absolute benefit from a larger item. Witness inflation hurts density and may increase validation cost together. |
| Greedy budgeted selection | Batch sort by density and select while capacity permits | Cheap frozen-profile control, with poor worst-case examples. A periodic refresh can miss short bursts. Charges for resets and churn matter. |
| Small offline optimum | Exact subset DP/enumeration under frozen assumptions, or explicit state search on tiny replay | Diagnostic for opportunity lost to speculation and transitions. Offline lookahead is unavailable online. State-space growth and cost-model simplifications limit generalization. |
| A4 as specified | Positive estimated benefit, per-template EWMA and lowest estimated benefit per byte for eviction | Can reward reuse that survives churn and reject cheap/frequently invalid entries. Cold priors, within-template variation, synchronized policy revokes and large witness sets can cause score error. Test separately from optional refinements. |

## Complexity assumptions and bounds

Let $K$ be candidate scores per pass, $T$ templates, $H$ recorded history observations, $V$ residents, $U$ update events, $L_u$ matched posting lists’ total length for event $u$, and $A_u$ the number of affected entries. Let $D_i,G_i,Z_i$ count unique record dependencies, guards and encoded witness/provenance references for bundle $i$. Use constant-size comparable keys and hash tables with expected constant lookups. Storage and CPU bounds depend on the future implementation because §8.4 specifies the decision heuristic, not data structures.

| Work | Conditional time bound | Auxiliary or retained cost |
| --- | --- | --- |
| Online EWMA and training | One linear pass over $H$ observations for training. Constant work per admitted statistic update with aggregates already available. Looking up the affected keys for an event is separate. | $O(T)$ templatized statistics for a fixed number of scalars. Raw history/logs $O(H)$ if retained for analysis. Per-key statistics extension takes $O(K)$ for tracked keys. |
| Scores and victim selection | Score $K$ candidates in $O(K)$ from available aggregates. A deterministic resident sort costs $O(V\log V)$ for one batch. A heap costs $O(d\log V)$ to remove $d$ victims when scores are current, plus updates and store cleanup. Full score drift may force an $O(V)$ rescore/heap rebuild at every cadence. Linear scan for each eviction costs $O(dV)$ in the worst case. | $O(V)$ heap/sort metadata plus measured posting and evidence bytes. Eviction cleanup may cost proportional to the removed entry’s $D_i+G_i+Z_i$ on an append/delete design with bounded record access. |
| Controls and offline search | Hash/list LRU recency work is expected constant per touch plus actual evictions. Aging or heap-based LFU has counter/refresh overhead. One sort for density-greedy is $O(K\log K)$. Small integer DP costs $O(Kb)$ time for $b$ budget units and $O(b)$ objective space. Explicit subset/state enumeration can be exponential in candidates. | DP reconstruction may require more memory or recomputation. Dynamic replay search grows with the number of feasible states and transitions. |
| Invalidation and repair | With fixed keyed/wildcard guard shapes, $O(\sum_{u=1}^U(1+L_u+A_u))$ expected matching/marking operations before repair and storage I/O. Broad invalidation can affect every resident per event. Each lazy rebuild adds current fresh evaluation, witness encoding and registrations. No amortized constant bound for arbitrary event/query sequences. | $O(\sum_{i\in\mathrm{resident}}(D_i+G_i+Z_i))$ for logical retained registrations and evidence, plus payload and indexes. Peak includes transient candidates and old/new replacements. |

The byte cap bounds the selected accounted footprint. It does not bound witness enumeration for a rejected candidate or the cardinality of a join upstream. B0 ownership and List/Count grouping are expected linear before sorting and policy lookup. Resolver cost is output-sensitive in explored joins and proofs. A successful hit may still traverse all witness/authorization references or encode their full output. [M1 evaluator complexity](../m1-exact-evaluator.md#complexity) · [Witness growth and equivalence](a4-correctness-obligations.md)
