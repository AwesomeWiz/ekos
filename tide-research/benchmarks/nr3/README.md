# TIDE NR3 · Final mathematical qualification

28 December 2026 · research-benchmarking · e11c2dc7d1f09d222a80a94b78f0b65aa1b89e7b

**N2. Stop speculative algorithm development and complete the AEKOS systems research.** There is a precise mathematical result worth retaining. Under a strict deterministic comparator with advance buying and free storage the worst-case factor is exactly fK for uniform expiry caps. For f physical choices with different caps it is their sum. The matching lower bound applies to any deterministic policy, strengthening NR2's separate lower bounds and policy-specific example. Its proof adapts known adversaries. Priority is unresolved. Three requested full publication texts could not be obtained, and no genuine offer calendar demonstrating K>1 was identified. No N3 claim, empirical advantage, production change or reversal of NR1's decision.

Read [proof.md](proof.md) for the definitions, complete derivation, information model and counterexamples. [sources.md](sources.md) identifies primary sources, explicit reductions, access limits and application references. [register.json](register.json) records full-document hashes and search strings. Inspect [check.py](check.py), [game.py](game.py), [evidence.txt](evidence.txt) and [game-results.txt](game-results.txt) alongside the proofs.

## Classification

| Claim | Decision |
|---|---|
| A novel general acquisition algorithm | Reject. Sparse covering, lease purchases, thresholds, interval packing and checks represented by one-use actions are established ideas. |
| A new parameter | Reject generic novelty. K is a local forward interval packing number. It is neither ordinary overlap depth nor a permit menu size. |
| Parameterized competitive analysis | Retain internally. The matching deterministic construction uses fixed prices and known, laminar calendars. It requires expensive missed opportunities. The proof does not establish publication priority. |
| Four NR2 guarantees | Verified in the stated model using declared caps. With loose caps the scaled algorithm's guarantees use those caps. Actual K=1 alone does not give 2f for arbitrary scaling. Exact optimal paid-storage constant and randomized joint dependence remain unproved. |
| Enterprise application | Unverified relevance beyond monotone expiry. Keep generation boundaries, source checks and recipient-bound release independent of cost optimization. |

## Code audit

* [NR2 policies](../nr2/policies.py), run and audit. A start at tick t has exclusive end above t. live drops expired, cut and denied holdings first. An already absent balance expires only on a cut or denial, never merely because an unpurchased offer elapsed. Zero-capacity actions can be selected at zero increment. Units are the LCM of integer caps. Rents are charged only upon continuation, including at idle ticks. Last-tick retention after service is free. Fresh intentionally discards. Validation is an optional prepayable success token for eligible versions, charged once per chosen token including unused actions. All actual mathematical comparisons use integer inputs.
* These are trusted research routines. Neither module fully enforces the theorem contract. In particular run lacks comprehensive numeric, shape, positivity and caps checks. For example negative prices can produce nonsense, cap zero can cause division by zero and a cap below K can invalidate the proof. Assertions can be disabled. audit retrospectively tests supplied caps for scaled runs. It cannot establish they were available beforehand. The NR3 harness validates the generated schedules for the main grid and independent dual checks. No claim of a security enforcement boundary.
* The callable receives the whole list. Inspection shows decisions only use the prefix, current prices, declared caps and stored history. The avoidable-repeat diagnostic slices through the current tick only. Separate retrospective auditing and exact optimization use future rows. The offline [reference](../nr2/reference.py) may buy before need, drop, keep or replace, including while an item survives. It pays minimum sufficient check sum, as it should when unused checks have no future value. Its independent-level expectation recursion is not an optimal controller for arbitrary correlated histories. The deterministic trace solver knows future requests by design. Its state carries deadlines only, assuming cut events, version identity and sound families supplied externally. No hidden prediction advantage was found in the reviewed online decisions.
* Feasibility here means membership in a supplied legal proof with currently paid checks. Neither routine verifies semantic completeness, missed revocations, principal continuity, real time of dispatch, actual issuer behavior, query latency, network costs or source validity. An adversary withholding revocations is outside all results. No actual evidence is acquired.

## Reproduce independently

Use standard Python 3.10+ with assertions enabled. From the research-benchmarking worktree run the following in PowerShell.

~~~powershell
Set-Location tide-research/benchmarks/nr3
python -B check.py
python -B game.py
Push-Location ../nr2
python -B verify.py
Pop-Location
~~~

NR3 uses the adjacent unchanged NR2 prototype for the exact policy under test. Its new reference and game use independent algorithms. No write flag, external service or experimental installation is needed. Compare stdout with the two recorded text files. NR2 replay ignores timing fields. NR3 is a cost study with no timing claim.

### Falsification

For fixed proof choices the independent oracle covers the first unsatisfied use of an item by trying every possible earlier purchase and last covered use. Then recurse on remaining uses. Overlapping selected purchases are schedulable by dropping redundant copies. Nonnegative rents mean a minimum schedule never needs a tail after its last assigned use. Taking the minimum over schedules of proofs is exact. On the new random cases this also agrees with NR2's deadline-state DP. The independent packing check enumerates subsets. It checks every legal offline interval prefix, private proof for every blocker member, current validation column, bill and item-specific inequality.

| Three-tick exhaustive panel | Enumerated inputs | Maximum positive-OPT ratio |
|---|---:|---:|
| Offers | 4,500 | 4 |
| Charges | 18,000 | 3 |
| Scope | 32,000 | 9/4 |

Each panel uses all 125 sequences of idle, either singleton, conjunction or two alternatives. Offers crosses all 36 pairs of horizon-clipped three-tick calendars. Charges fixes one reversal and crosses all price pairs 0–2, all constant binary rent and check pairs. Scope crosses all 16 pairs of cut masks with all 16 pairs of denial masks after tick zero, removing entire incompatible alternatives. Some mask sequences describe equivalent behavior. These 54,500 panel rows overlap and do not exhaust the full joint space. Exact first maximizers and caps are recorded. Zero-optimum traces require zero expenditure.

* Uniform hidden-target advance subsets and one-physical-item reactive traces check K=1..9. Scaled tie ordering also attains fK for all f,K=1..8 on a separate phase construction. Only the induction in proof.md establishes necessity for all deterministic policies.
* [game.py](game.py) computes minima for a single adversary, not minimax values over all possible adversaries. F maps each achievable restricted offline cost to least online payment for a complete node. P does so for prefixes interrupted by an ancestor purchase, excluding that purchase. A leaf can be suppressed at opening, or incur K singleton purchases. An interrupted leaf can expose its first request for zero internal payment. At each higher level combine M completed children or a prefix followed by interruption and a purchase at this level. Cap offline sums by the node opening price. Combine K phases and include the opening option. Min-plus composition works because child deadlines never cross child boundaries. Extra same-phase purchases are dominated. A separate action-subset simulation with an independent interval optimum matches every conditional minimum on 24 small calendars. For f=2, K=2, N=64, M=256 the minimum positive-optimum ratio against that adversary is 63/16, approaching 4. The game tests uniform caps only.
* A repeatable failure for the three simple heuristics uses two alternatives priced 1 and 2 with identical advertised ends. Cut only the cheaper one at every subsequent tick. Rental, capgreedy and expiry spend T against 2 as T grows, despite K=1. At T=60 all three spend 60, scaled spends 4. This rules out these specific policies. It says nothing about every existing leasing algorithm.

### Comparative confirmation

No change to NR2 or tuning on the following cases. The new 64 seeds 3300–3363 use three items, five ticks, one duration drawn from 1–3, two fixed durations, variable fees, cuts and denials. All online policies receive the same public caps (3,1,1). The additional 256 cases are all eight-day rain bit strings with prices (1,3,6), durations (1,5,12) and no fees or cuts. Only here does the stationary permit algorithm apply. The implementation follows Coester–Turoczy Algorithm 1, tying by lowest index. Exact permit DP starts at the first uncovered rain day because postponing a purchase cannot shorten absolute validity. Totals are comparable within columns only.

| Cost | Original 96 | New 64 | Permit 256 |
|---|---:|---:|---:|
| Offline |3267|1324|913|
| Rental |3505|1369|1024|
| Cap-aware greedy |3562|1426|1024|
| Expiry-aware |3535|1393|1530|
| Interval partition adaptation |3972|1574|1544|
| Unscaled decay |3849|1556|1394|
| NR2 scaled |4124|1562|1394|
| ESA 2026 Algorithm 1 | outside domain | outside domain |1103|

NR2 scaled was worst among all nine original policies on the 96 traces. Rental again cost less on the 64 new traces. Even the simpler stationary permit algorithm outperformed scaled in total on its own domain. No statistical or production inference. The designed adversaries explain worst-case behavior, not anticipated frequency in an enterprise.

## Review instructions for Alen and the academic guide

1. Freeze the comparator before reviewing code. Independently derive whether any paid column can contain more than K_i reset-separated mass segments. Challenge boundary timing, rent exhaustion, advance purchases, unused checks and cap knowledge.
2. Draw the two-level calendar with k_1=k_2=2. Interrupt a child on its opening, first request and final tick. Check that each phase loses at most one child cover in the induction and that a prior purchase cannot carry between nodes. Verify increasing N leaves the promised caps unchanged. Test the zero-OPT branch explicitly.
3. Replay the recorded cases. For challenges record the entire trace, caps declared before the run, receipts, first unpaid row or failed dual inequality, and a legal offline schedule. Distinguish the compressed game from the explicit simulation.
4. For priority, inspect the three incomplete publication texts identified in sources.md. Try to encode late expensive long permits with cheap short phases and conversely. A reduction must preserve sparse and dense suffix costs, available starts, adversary knowledge and exact constants. If already covered, classify the analysis N0. No independent review is claimed.
5. Do not revive development solely on a missing citation. The useful systems work remains evaluation of existing evidence acquisition, source coverage, freshness and release costs on genuinely authorized traces.

## Publication scope and independent handover

The investigation is closed at N2. [NR1](../nr1/README.md) rejected maintenance-kernel novelty. [NR2](../nr2/README.md) and NR3 report expiry-sensitive bounds under restricted assumptions. Independent mathematical verification is pending. Publication priority is unresolved, particularly against the three partially reviewed works by Kimbrel, Abshoff et al. and Feldkord et al. The scaled policy was worst on average in the original controlled comparison. Practical AEKOS relevance for K greater than one remains unverified.

Keep the AEKOS systems manuscript focused on implemented capabilities, measured limitations and the [FR1/G1 evidence](../final-research/README.md). The [Zep comparison](../zep-review/README.md) has separate controlled workloads. Any treatment of the provisional theorem belongs in a separate theoretical note. No NR2 or NR3 policy is authorized for production integration. The independent review does not gate systems completion.

Alen and the academic guide should independently reconstruct the theorem from proof.md before running check.py and game.py here. Scrutinize the online information available at each purchase, forward interval packing, interruption of a child in the nested adversary and heterogeneous declared caps. Check that the upper and lower bounds use equivalent feasibility, advance buying, retention and zero-optimum conventions. Compare against the leasing and expiration-caching results in sources.md. Report a counterexample or an explicit reduction with preserved costs if found. A successful replay alone does not establish originality.
