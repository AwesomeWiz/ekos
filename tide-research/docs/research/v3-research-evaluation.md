# V3 controlled research evaluation

24 December 2026. Read results/v3-comparative.json and results/v3-audit.json under benchmarks/conversation. Scripts freeze_v3.py, evaluate_v3.py and audit_v3.py respectively author, execute then independently rescore selected aspects of the run. Never overwrite frozen files. The 150 new cases use 15 synthetic repository subjects drawn from V2, ten cases per subject, five subjects per split. Family lists differ across development, tuning and held-out groups. Repeated templates and graph skeletons limit independence. Names and fixture patterns were visible to the implementer. This is a controlled specification test with no blind validation. The ten V1 questions received fixture-selected fields. V3 runtime has no labels or prebound answers.

Questions SHA256 4e69fcbf20054e4fcb6c668f9db628e2a57b32ca4a74261b00598dea65d96248 and labels 6a2572eb204bd6ede6213d51ee58d8105f33813f719df2c3ccb87a6ebe9f164c were frozen before operator implementation. Expected status, exact set of source document IDs and literal value substrings are scored together. This cannot judge all wrong wording or entailment. Replacement and withdrawal are empty eligible slices here. Separate application and dependency tests exercise transitions.

## Paired observations

| Mode | Correct /150 | Held out /50 | Releases | Exact citation sets on releases | Flagged outputs | Mean ms |
|---|---:|---:|---:|---:|---:|---:|
| B1 normalized BGE cosine top 3 |95|20|17|14|3|1.303|
| B2 lexical overlap top 3 |95|20|30|20|10|1.583|
| B3 lexical plus adjacency top 3 |90|20|30|15|15|1.657|
| B4 fixed reciprocal rank fusion top 3 |99|20|26|20|6|1.549|
| B5 intent routing top 3 |95|20|30|20|10|1.556|
| B6 existing automatic V2 full catalog |105|20|20|20|0|0.948|
| B7 typed eager |150|50|50|50|0|9.155|
| B8 typed progressive |150|50|50|50|0|8.570|

B1–B5 use actual rankings and the same V2 deterministic answer reader. B5 uses an intent switch. Independent replay through R2 Planner.plan with two registered cost and utility estimates reproduced its chosen-candidate answers on 150/150. The injected estimates are heuristic. B6 includes R2/R5 on bound exact fields. B7 performs an extra eager full lexical pass. B8 resolves before additional computation. Every mode receives the same authorized source snapshot. B1–B5 restrict the answer reader to three rows, so these are unequal coverage controls. B1 is a vector retrieval control without a generative LLM or Chroma round trip. B3 follows explicit fixture edges in memory. No live Neo4j, external GraphRAG, remote inference or simulated quality scores. The benchmark makes zero generative calls, with zero prompt and completion tokens. Embedding work is billed separately.

Among 40 gold first subjects for exact or structured releases, 40 bound correctly, 40 appeared in the top three and none were missed. Conditional precision and recall were both 40/40. All ten explicit collisions were detected. No resolution on five negative names. These denominators exclude missing-field questions and do not cover open-domain entity linking. B8 validated 150 plans. Outcomes were 40 structured answers, ten partial excerpts, 65 missing, 20 clarifications, five conflicts and ten historical refusals. All 50 positive releases matched citations and required literals. Zero false abstentions, zero flagged releases and zero out-of-scope IDs across 2,250 executions for the scope check only. Flagged means extra sources or an emitted result missing required literals. It can include incomplete responses. It is not an independent hallucination rate.

B1/B2/B3/B4/B5/B6 mean selected precision and recall on labeled positives were .367/.607, .467/.850, .467/.850, .460/.840, .507/.910, .283/1.000. B8 reports 1/1 on final selected documents by construction. Its reads list measures selected output contributors, not all evidence accessed. No retrieval-quality comparison should use those as equivalent. All B7/B8 catalogs are fully materialized and inspected. B7 to B8 selected text declined from 161.04 to 17.09 bytes per case. The mean wall difference of 0.585 ms is descriptive only. No reduction in model calls was possible. The one-pass timings include Python allocation tracing and overlap with other local work. Model import, eligible snapshot construction, HTTP delivery and shared BGE encoding are excluded. B8 mean process CPU was 12.292 ms, acquisition including planning 7.403 ms, observed total 8.570 ms versus heuristic prediction 1.148 ms including zero defaults on empty snapshots. Instrumentation and other native threads affect CPU estimates. Peak traced Python allocations were 2,635,290 bytes excluding native weights and model initialization. BGE base en v1.5 snapshot a5beb1e3e68b9ab74eb54cfd186867f64f240e1a used two CPU threads and one normalized query plus eligible document batch per nonempty case. Shared batch latency averaged 943.45 ms including zero for empty cases. No evidence supports general speed or quality superiority.

Paired B8 versus B6 accuracy difference +0.300, descriptive scenario bootstrap interval [+0.193,+0.413], 2,000 resamples over 15 blocks. This combines grammar, coverage and operator changes. Held-out family composition favors typed operations absent from the controls.

## Ablations

| Change from B8 | Correct /150 | Interpretation |
|---|---:|---|
| Remove enriched fields and edges |105|Combined metadata effect|
| Remove explicit synonym list |130|Other automatic aliases remain|
| Use V2 without typed extensions |105|Multiple changes confounded|
| Fixed lexical document ranking |150|Small catalogs never required semantic choice|
| Eager acquisition |150|Same answers|
| Top three only |125|15 flagged releases, including hidden ambiguity within eligible records|
| One excerpt |140|Ten incomplete releases|
| Remove arithmetic value input |140|Disables numerical support, no LLM substitute|
| Omit prior question |140|Follow-up losses|

Four separate injected corruptions of metadata, arithmetic, graph and text candidates retained valid citations. All four unverified drafts existed and all four were withheld by the live verifier in test_mutated_candidate_is_withheld. No unsafe release path was enabled. Dirty-set arithmetic over 32 independent pairs and one changed input recomputed one pair in 0.711 ms versus all 32 in 11.009 ms averaged over twenty in-process iterations. This does not measure transactional invalidation. Nested OR proof survival is a separate regression. The experiment cannot establish persistent reuse, A4 or distributed consistency.

## Related work and hypotheses

Access-path selection and cost estimation have a long history. [Selinger et al., IBM](https://research.ibm.com/publications/access-path-selection-in-a-relational-database-management-system). Translating questions into executable symbolic programs also has prior art. [Neural Symbolic Machines](https://arxiv.org/abs/1611.00020). Adaptive route selection, interleaved evidence gathering and graph summaries have distinct existing treatments. [Adaptive-RAG](https://arxiv.org/abs/2403.14403), [IRCoT](https://arxiv.org/abs/2212.10509), [GraphRAG](https://arxiv.org/abs/2404.16130).

Joint and alternative support have formal provenance foundations. [Provenance Semirings](https://web.cs.ucdavis.edu/~green/papers/pods07.pdf). Incremental maintenance and change propagation precede this work. [DBToaster](https://arxiv.org/abs/1207.0137), [Acar, CMU](https://csd.cmu.edu/academics/doctoral/degrees-conferred/umut-a-acar). Time semantics and citation evaluation require explicit contracts. [Temporal database semantics](https://www2.cs.arizona.edu/~rts/pubs/ISJune96.pdf), [ALCE](https://arxiv.org/abs/2305.14627).

A testable future contribution would be a minimal authorized witness acquisition rule preserving ambiguity and completeness under snapshot replacement. Compare equal-budget frontier expansion against exhaustive evaluation and prove noninterference for excluded rows. A second hypothesis is that rechecking independent proofs reduces recomputation under realistic churn. Both require blinded workloads, independent source authority and measured end-to-end release costs. Novelty remains unverified.
