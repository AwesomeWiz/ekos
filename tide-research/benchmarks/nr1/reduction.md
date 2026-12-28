# Equivalence test and reference pseudocode

**Verdict N1.** Reject the proposed mechanism as an independent algorithmic contribution for the [specified fragment](semantics.md). There is a constructive N0 result for the paid-input-free maintenance kernel: ordinary counted relational maintenance implements the same transitions including the private dependency state. No single implementation was shown to deliver the entire operational contract at equal measured cost. Paid observations, trusted authority and release are external interfaces. The combined proposal merits engineering evaluation only. A research problem can be important without the offered algorithm being new.

## Constructive compilation

Use a fixed finite catalog for a maintained query and cut family. Every relation is keyed by scope including publication and the appropriate immutable identities. Share subexpressions when these keys coincide. A convenient relational encoding is

    Candidate(x), Version(x, valid_from, valid_to, tx_from, tx_to, source_version)
    Positive(x), Negative(x), Allows(p,x), PermittedResource(p,r), Requires(x,r)
    CoveredBy(x,c), Active(c), CurrentPublication(s,j), ActiveMapping(m)
    Proof(d,y), Needs(d,x), RequiredGuard(d,g), ValidGuard(g)
    BoundQuery(q,p,v,t), Head(source,position,generation), Obligation(key,kind)
    Witness(d,x,source_version,locator), Deadline(key,time)

Compile interval selection, source qualification, possible authorizations and admission to Eligible(x) before deriving values. Denied rows never cross the trusted execution boundary. Unknown or failing checks produce a separate error relation. Every potential proof, including currently absent paths, either exists in the finite grounding or is represented by an equivalent indexed join that will discover new matches. Never generate the upper universe from current positives alone.

    Closed  = distinct(Negative union project_x(CoveredBy join Active))
    Lo      = Eligible join Positive
    Hi      = Lo union (Eligible anti-join Closed)
    Bad_b   = (Needs anti-join_x b) union tagged_invalid_guards  for b in {Lo, Hi}
    Live_b  = Proof anti-join_d project_d(Bad_b)
    Keys_b  = distinct(project_y Live_b)
    Bounds  = (count(Keys_Lo), count(Keys_Hi))
    Proofs  = Live_Lo join Witness
    Open    = Keys_Hi except Keys_Lo

Guard requirements here are deterministic shared prerequisites. Encode uncertain predicates as candidate atoms, never as false guards. In the simple fragment version intervals determine which *observed* records qualify. For absent candidates potential time is determined by their envelopes. Coverage is evaluated for the selected point. For nonground plans compute both positive query joins directly on Lo and Hi, and keep provenance keys through projection. Exclusions are missing incidences in an outer domain. Maintaining Bad using presence thresholds handles an overlapping coverage withdrawal even with no fact delta. Explicit blockers can be projected from Bad_Hi with the closing receipt for each missing atom. A separate dependency on Closed remains necessary even if a redundant receipt is removed. Exact and permitted are separate booleans.

Each union is a set union with distinct at identity boundaries. Physical collections can use signed multisets internally. Zero-support outputs must still have a domain row, and global empty counts need an explicit zero seed. Keys, evidence, guard validity and release readiness are separate sinks. DBSP differentiation or Differential Dataflow with arrangements, joins, reduction, distinct and anti-joins suffices. For a simultaneous change to X and Y the full join delta is

    ΔX ⋈ Y_old + X_old ⋈ ΔY + ΔX ⋈ ΔY.

Equivalently process ΔX against Y_old and ΔY against X_new. Consolidate by logical identity, then apply zero crossings. Updating both sides against old inputs alone loses a newly completed proof. For recursive derivations use an appropriate fixed-point algorithm outside this costing claim. The two time coordinates are data, while stream progress controls when the output is stable. An engine frontier alone cannot certify a provider's coverage or authorize a user.

## Reference procedure, not a new algorithm

State holds indexed receipt counts close[x], lower/upper atom bits, reverse incidence lists users[x], per-proof missing counts miss[b,d], and per-key live proof counts n[b,y]. Include active witness lists, input generations and timer dependencies. For a conservative reference, enumerate all proofs at build time. Use smaller join indexes in competitive baselines.

    BUILD(cut, request):
        require verified recipient, trusted consistent cut and complete finite envelope
        compute admission and conflict relations over permitted evidence
        compile admitted query, both bit planes, proof incidences and guard indexes
        miss[b,d] := number of false inputs to d on plane b
        n[b,y] := number of d for y with miss[b,d] = 0
        count[b] := number of keys y with n[b,y] > 0
        retain current source links, blockers and clock deadlines
        issue only through RELEASE

    REPAIR(batch, target):
        block reads of any state whose validity barrier has failed
        verify contiguous old/new sequence, lineage and target authority
        if gap, incompatible remap, unbounded domain expansion or unverifiable source:
            discard affected readiness and require a fresh trusted snapshot or abstain
        stage a private consistent target version
        route both before and after images, range events and due timers
        union all affected candidate, receipt, policy, provenance and integrity keys
        adjust receipt multiplicities, permissions and native version links
        for each affected atom or prerequisite once:
            derive old and final (lo,hi), with false <= true
            for each plane whose bit changed:
                for d in users[atom]:
                    delta_missing[plane,d] += old_bit - final_bit
        for each touched (plane,d):
            old := miss[plane,d]
            miss[plane,d] += delta_missing[plane,d]
            step := indicator(miss[plane,d]=0) - indicator(old=0)
            delta_live[plane,key(d)] += step
            update active proof and exclusion references even on zero net key change
        for each touched (plane,y):
            old := n[plane,y]
            n[plane,y] += delta_live[plane,y]
            count[plane] += indicator(n[plane,y]>0) - indicator(old>0)
        rebind changed provenance, authority, guard lists and lease dependencies
        check integrity, cut equality, no pending work, nonnegative counts and Lo subset Hi
        atomically install the new internal snapshot, including failure states
        if checks fail, invalidate readiness and do not serve the previous cut as current

    RELEASE(request, state):
        authenticate recipient and verify query, cut, disclosure scope and coverage
        if authority stale or unresolved: withhold
        if admitted constraints inconsistent: withhold factual claims
        project status and required proofs according to the requested contract
        revalidate lineage, all contributors and blockers before sealing
        require atomic authority recheck at recipient-bound claim or withhold
        never treat this design step as a production composite grant

A per-query timer can cross a valid boundary without a fact arriving. Discontinuous observation advances require all crossed endpoints. Changes to proof structure require add/remove-incidence deltas or rebuilding the affected fragment. A policy change affects both support and the universe from which negative evidence was derived. Withdrawing a publication invalidates all receipts tied to it, including cached queries whose answer remains textually identical. Consume policy and coverage inputs as first-class deltas. Recompute consistency even when key counts do not change.

## Stable answers and acquisition

For a fixed snapshot, a truth assignment to the circuit inputs has a region on which the requested output is constant. For threshold k, retaining k certified distinct witnesses suffices for true. Keeping at most k−1 possible keys suffices for false. For set answers preserve support for every returned key and block all routes to every excluded key. A local single-flip sensitivity test cannot justify ignoring simultaneous flips. A constant scalar never warrants reusing an old recipient-bound receipt. These are ordinary sufficient Boolean certificates. The dependency arrangement is a sensitivity index over inputs, not evidence of a new index class.

For a bounded action family and finite horizon the exact comparator is an ordinary budgeted decision tree. Let utility be a lexicographic pair (probability of a releasable target, negative expected acquisition cost). At a terminal state use (1,0) for a valid target and (0,0) for abstention. For each admissible action a within budget with branches o, consider

    (0, −c(a)) + Σ_o Pr(o | history,a) V(history+a+o, budget−c(a), steps−1).

Maximize over these and stopping. Cache only truly equivalent posterior and authority states. With a finite tree this is exponential in the worst case. For equal-cost independent tests on a simple OR order by decreasing success probability. For unequal positive costs use decreasing probability/cost, by exchanging adjacent tests. For AND use failure probability/cost. This result does not transfer to overlapping proofs and correlated pages.

A cheap practical control picks a currently required undecided obligation with the lowest verified charge, batches identical scopes and stops on certification or budget exhaustion. Give this and a prior-aware policy to every baseline. A second control monitors actual cumulative maintenance work against a predeclared rebuild budget and switches to fresh if exceeded. With frozen target, positive verified rebuild cost F and abortable repair, stop at F and rebuild. Ignoring indivisible overshoot and shared work, total is at most min(R, F)+F if R≥F and R otherwise, hence at most twice the better of these two fixed paths. This is a generic fallback bound. It assumes a known F, accounts for no history benefit and proves no benefit over an engine with the same fallback. Charge estimation and failed work explicitly.

## Equivalence and limits

| Mechanism | Existing construction | What remains external |
|---|---|---|
| Separate proof and exclusion sets | Positive provenance plus complement relative to a finite domain and anti-join counts | Legitimate bounds on that domain |
| Alternative derivations | Shared AND/OR circuits, semiring sums/products, ATMS environments, PAGR section 18 | Exact enumeration policy and protected resource bindings |
| Coverage sensitivity | Predicate containment, slice-to-atom incidence, range subscriptions, LFTJ sensitivities | Trust in issuer statements |
| Historical and policy changes | Interval joins, typed version selection and materialized authorization relations | Verified consistent cut and present-time authority |
| Partial and exact results | Lower/upper databases and distinct count projections | Correlated worlds may defeat tightness |
| Local repair | Counting IVM, differential circuits and change propagation | Atomic install and recovery discipline |
| Stability and selective access | Boolean certificates, gap witnesses, decision-tree acquisition, stochastic cover | Priors, trustworthy API completeness and budget |
| Release | Current authorization barrier joined with result obligations | Independent issuer/ledger synchronization and recipient handoff |

This is a reduction to existing techniques and a concrete equivalence witness. It is not a proof that a particular SQL optimizer automatically chooses the same indexes or cost. An indexed counting baseline can literally use the same lists, counters and event routing, including a blocker table and provenance, matching the reference work and storage up to representation factors. Giving only the proposed system those indexes would create an artificial win.
