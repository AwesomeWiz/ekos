# TIDE NR2 · Dynamic evidence acquisition

28 December 2026 · isolated mathematical investigation · baseline e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b

**N2 — unresolved comparison.** Proceed only to independent theorem and prior-art review. Stop any claim of empirical superiority, general stochastic optimality or production readiness. NR1's rejection stands. A, the generic tree in B, classic leasing in C and ordinary proof repair are established mechanisms. The sole surviving question is whether the item-specific bound for disordered purchase expirations with rent in C–E is already implied by prior work.

* [Model and reductions](model.md) defines information, costs, comparators, lower bounds and exact references.
* [Restricted proposition](bound.md) gives the algorithm, derivation, adversaries and attempts to eliminate it.
* [Literature](literature.md) and [actual search history](search-log.md) include access limits and primary links.
* [References](reference.py), [policies and dual audit](policies.py), [checks and generator](verify.py), [observations](observations.csv).

The potential contribution is a guarantee for controls that can pay in advance for a currently offered version, even though later versions of the same offer may end earlier. Bound the number of disjoint later lifetimes fitting under one earlier purchase. A policy that divides each purchase price by this declared bound for credit accounting, while paying actual prices, has a competitive factor given by the maximum sum of these bounds over a blocking set, plus one per rentable member and one per check. See the proof for exact counting. It recovers the tight deterministic width bound without rent under monotone expiry. For a single required item per tick the dependence on expiry disorder is unavoidable even against oblivious sequences in the zero-rent model. The abstract actions have no inherent enterprise novelty. If trusted publications always cut old versions or have monotone expirations, the disorder parameter may be identically one in practice.

## Reproduction

From the research-benchmarking worktree in PowerShell, using Python with assertions enabled and standard library only.

~~~powershell
Set-Location tide-research/benchmarks/nr2
python -B verify.py
~~~

Default replay reads the CSV, compares every deterministic field and ignores timing differences. The optional --write replaces observations including timings. Use a disposable copy for regeneration. Measured under CPython 3.13.17 Windows x64. The small references are intentionally exponential. No live data, credentials, hosted models, authorization changes or production integration.

## Tests and comparisons

* 3,429 combinations of three prices in {0,1,2} and all nonempty families of nonempty three-item rows. Compare weighted cover with exhaustive feasible supersets.
* 4,000 three-tick schedules. Five possible requests per tick, durations 1 or 3 for item one and fixed 2 for item two, two fee/check profiles and optional middle cut. Compare offline DP against independent whole-schedule enumeration. Check nine policies for mandatory service, paid costs against OPT and the two credit bounds against every feasible interval. These are exhaustive over these axes only.
* Exact adaptive and fixed order tests for one-positive OR through n=7, six-bit address and independent OR with probabilities (1/2,1/2,9/10) and prices (2,2,3). Address costs 3 adaptive vs 4.5 fixed. Independent OR tests high success per cost first at 3.3 expected for both optima vs 3.75 for cheapest-first. A two-stage revealed-demand example checks 1.5 expected online vs 1 offline. These B results use different information from C–E. There is no head-to-head numerical comparison across them.
* Raw CSV contains 109 traces times nine policies. 96 paired synthetic cases use seeds 0–31 per mode, three items and six ticks. The remaining 13 are deterministic adversaries or sanity cases. They are excluded from averages. In fifo, durations are 4,2,3. In rolling, fresh offers last 1–4 ticks with public conservative caps 4. In change, FIFO is combined with cuts and denials filtering entire alternative proofs. Rents and checks are integer 0–3. Each seed repeats base demands across modes. These are deliberately small dependent samples, without population inference.
* The online actions use current and historical data only. Public caps are passed to every policy. No frequency estimates or future demands. Exact offline may prefetch. Fresh buys the cheapest proof anew. Cheapest pays incremental costs and retains until invalid. Rental adds eviction when the next positive bridge would reach cumulative purchase price. Expiry uses that eviction and divides missing prices by today's offered duration. Capgreedy uses the declared cap in place of duration. Cover raises dual balances and holds until hard expiry without pricing rent in the decision. Partition combines those rows with global per-key windows closing at earliest seen expiry or before crossing purchase price in cumulative rent. It is an adaptation of the interval idea. Decay and scaled are the unscaled and scaled policies in bound.md. All charge checks, unused actions and actual rent.

### Measured results

Totals across the same 96 traces. Mean and max are per-trace total/OPT. Held is paid-or-free retained item boundaries. Repeat counts all later purchases of a key, including across resets. Local counts repeats where the previous purchase was still legally extendible through today and its incremental missed rent was strictly cheaper than buying today. This local diagnostic ignores the new purchase's later lifetime. It is not an estimate of globally avoidable expense. Time is median microseconds per six-tick trace, including instrumentation and excluding the independent audit, using perf_counter_ns. A single timed pass is noisy.

| Policy | Buy | Check | Rent | Held | Repeat | Local | Total | Mean | Max | µs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fresh |2988|985|0|0|418|188|3973|1.212|1.548|247.35|
| Cheapest |2035|981|640|428|179|0|3656|1.124|1.643|189.30|
| Rental |2107|975|423|330|222|8|3505|1.070|1.258|191.00|
| Expiry |2134|951|450|339|215|11|3535|1.082|1.350|361.85|
| Capgreedy |2173|946|443|340|224|9|3562|1.089|1.500|386.30|
| Cover |2326|989|734|492|222|0|4049|1.249|1.815|328.95|
| Partition |2523|995|454|360|291|42|3972|1.212|1.707|371.35|
| Decay |2391|993|465|365|287|9|3849|1.173|1.556|330.45|
| Scaled |2841|963|320|309|366|65|4124|1.262|2.650|360.00|

Offline total 3,267, median 14,325.25 µs. The repeated offline fields in the CSV refer to a single solve per trace. Per policy, 549/549 feasible ticks returned a valid checked proof and 27/27 empty families abstained. Availability across all ticks was 549/576. Correctness is against supplied proof membership. This cannot validate whether a real source signed the right assertion.

| Total | FIFO | Rolling | Change |
|---|---:|---:|---:|
| Offline |1077|1108|1082|
| Rental |1170|1210|1125|
| Expiry |1186|1226|1123|
| Capgreedy |1170|1267|1125|
| Partition |1368|1408|1196|
| Decay |1313|1349|1187|
| Scaled |1313|1624|1187|

**Negative result.** Rental had the lowest pooled online cost. Scaled had the highest. On rolling offers the conservative cap encouraged early discards and expensive reacquisition. Scaling helped in the designed four-alternative mixed case (6 vs 24 unscaled, OPT 1 at K=6), yet capgreedy also achieved 6. On the 60-tick two-permit check with a daily price 1 or permanent price 3, capgreedy paid 60, scaled 6 and expiry 3, matching OPT for expiry. Repeating the same request indefinitely with a permanent option makes capgreedy's ratio unbounded. The uncut failed separation and this two-permit case are additional assertions outside the CSV. No policy dominates these controls.

## Independent review for Alen and the guide

1. Before reading policies.py, reconstruct the interval LP and a separate tiny optimizer from model.md. Enumerate alternative virtual copies and early replacement. Check that unrestricted purchasing at an earlier start is allowed only at that tick. Compare costs on unseen traces before inspecting the recorded outputs.
2. Try to violate the packing proof with a pre-block purchase expiring mid-block, an inactive tight balance, simultaneous zero checks, a rent jump, and a cut followed by immediate regrant. For any failure return full ticks, prices, caps, legal offline intervals, charged blockers and the first violated inequality. Distinguish an invalid declared cap from an algorithm failure.
3. Re-derive the uniform hidden-identity lower bound with proactive buying. Check which claims disappear under demand-only access. Independently try to beat the mixed-width dependence. The product of the two isolated lower bounds is not established.
4. Obtain the full leasing and TTL papers identified in literature.md. Try reducing the scaled guarantee to a published online theorem by explicitly mapping offers, commitment times, rent, validation tokens, coverage and comparator. Check the 2026 parking-permit dual windows and the multistage interval reduction first. Cite theorem numbers and any factor lost. A reduction preserving the guarantee closes this as N0. A broken proof suspends the result. A repaired proof alone cannot establish originality.
5. Separately ask whether an approved source ever permits prefetch of overlapping nonmonotone offers under identical authority. If that condition cannot occur, deprioritize this direction for TIDE even if mathematically interesting. Retain N2 until independent comparison, scope relevance and any counterexamples are documented. No external review has been performed or implied.
