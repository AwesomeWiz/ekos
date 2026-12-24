# Conversational intelligence evaluation methodology

23 December 2026. This increment evaluates typed, source-authorized controlled questions, ranking and model probes separately. No demo account, guide database, live provider authorization or remote model was used. The benchmark cases are synthetic and may be inspected in code. The dev/tune/heldout labels aid protocol development; all new cases were authored and inspected during this milestone and are not an independently blinded final evaluation.

## Reproduction

Use CPython 3.12 with existing backend packages. Set HF_HUB_OFFLINE and TRANSFORMERS_OFFLINE to 1 for local BGE. From tide-research with the research package on PYTHONPATH:

```powershell
python -m benchmarks.conversation --output benchmarks/conversation/results/controlled-v1.json
python -m benchmarks.adaptive --mode measured --repeats 1 --output benchmarks/adaptive/consolidation-measured
python -m benchmarks.adaptive --mode simulated --partition heldout --output benchmarks/adaptive/consolidation-simulated
python -m benchmarks.evidence_support --partition heldout --output benchmarks/conversation/results/r5-heldout.json
python -m pytest -q -p no:cacheprovider integration-tests/test_conversation.py
python verify_team.py --all
```

Use new output names for subsequent runs. The synthetic-only runtime probe uses the existing qualification adapter and frozen multimodal manifest. Qwen3:1.7b digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7, runtime 0.40.25, CPU, Q4_K_M. The first command retains the original 2 s idle limit; the second uses the existing bounded text-only corpus API with a 30 s idle limit.

```powershell
python -m benchmarks.multimodal.qualify --endpoint http://127.0.0.1:11434 --allow-endpoint http://127.0.0.1:11434 --runtime-version 0.40.25 --model qwen3:1.7b --digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7 --context 2048 --quantization Q4_K_M --timeout-ms 60000 --gpu-layers 0 --authorized-synthetic --manifest benchmarks/multimodal/manifest-v1.json --output benchmarks/conversation/results/local-text-probe.json
python -m benchmarks.conversation.local_probe --runtime 0.40.25 --digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7 --output benchmarks/conversation/results/local-text-retry.json
```

## New controlled corpus

The trusted typed binding specifies needs/observations independently of question text. Sources include a role-aware author/committer contrast, revision lookup, paraphrase, explicitly rebound follow-up, two-source retry explanation, hidden/visible conflicts, missing evidence, injection-bearing provisional source and synonym with highly similar decoys. Exact temporal routing is tested separately with an existing typed exact fixture. The rankers use lexical overlap and character-trigram cosine vector proxy on authorized synthetic records. The proxy is not the measured BGE provider. The adaptive configuration uses R2 collect-all and R5 typed verification. Independently supplied field bindings can be prioritized after authorization. No graph provider or model is used in this new ten-case corpus.

| Configuration | Correct | Retrieval precision | Recall | Unauthorized candidates/claims |
|---|---:|---:|---:|---:|
| Character-vector proxy | 9/10 | 0.571 | 0.857 | 0 |
| Lexical | 9/10 | 0.571 | 0.857 | 0 |
| Adaptive both | 9/10 | 0.571 | 0.857 | 0 |
| Adaptive both + metadata terms | 9/10 | 0.571 | 0.857 | 0 |
| Adaptive + metadata + trusted field binding first | 10/10 | 0.643 | 1.000 | 0 |

Precision/recall average only answerable cases with nonempty gold sets. Correctness matches status, value and citation labels. Candidate sets are separate from used citations. The synonym-distractor case safely abstains in four modes and succeeds with a trusted field binding. This provides a narrow rationale to prioritize entity/field bindings when already verified, and no evidence that a model can resolve arbitrary synonyms correctly. No unsupported values or authorization violations were observed in these 50 executions. Raw rows record citation equality, value completeness, timing, candidate count and output bytes. These are in-memory typed fixtures; generation latency and real model context size are inapplicable. Do not represent this as free-form answer accuracy.

## Existing comparative controls

The independent existing R2 heldout scripted replay produces 38 cases per configuration. Fixed-vector 19/38, fixed-BM25 21/38, fixed-GraphRAG 27/38, fixed-hybrid 23/38, exact-first 21/38, adaptive 37/38, adaptive-no-fallback 31/38, adaptive-collect-all 34/38. These are simulated strategy results with reserved/simulated costs, not measured CPU performance or an estimate of real-model superiority. Failure rows are retained.

Actual BGE/Chroma CPU retrieval on scoped-vector-pilot-v1 (17 documents, 12 queries, one warmup pass, one measured repeat, two threads) returned recall@3 1.0, top-1 1.0, precision@3 0.333, zero authorization violations, zero failed calls. Mean 336.88 ms, range 239.96–568.89 ms for scoped retrieval including embedding. Setup took 93.98 s. Measured adaptive, graph and hybrid providers are unavailable in this comparison. This is a separate corpus from the conversational controlled study, and measures retrieval only.

R5 heldout evidence-support replay tested 15 cases per mode: concatenation 15/15, relevance 14/15, dedup 14/15, coverage 15/15, full 15/15. All modes returned zero unsupported claims and unauthorized releases. Includes existing reviewed structured and diagram cases. It does not represent live visual performance. The comparison exposes effects of context/fusion strategy, with constrained typed verification common to all modes.

## Local model probe

Discovery reports 40960 context tokens from Ollama, but admission used 2048. The original 2 s idle limit timed out on all three synthetic text calls. With 30 s idle and 60 s absolute limits, the same frozen TEST prompt passed 3/3, wall time 9.520, 8.588 and 0.497 s; provider model loads 7.531, 6.134 and 0.013 s. First-token timing unavailable. Generated outputs had two tokens each; timings are request completion including discovery, load and decoding. No new structured, streaming or general-answer capability is certified on this CPU instance. The model is pinned; no models were downloaded. These are separate observations rather than an isolated cold/warm statistical comparison.

## Acceptance for a future application release

Freeze an independently authored corpus with distinct entities and data across development, tuning and held-out partitions. Include exact/historical query and explicit capability refusals, current ACL and revocation races, multi-document coverage, explanatory and comparative answer claims, ambiguous referents, follow-up after withdrawal, lexically similar counterexamples, injection, and conflicting visible facts. Add independent qrels and claim-to-source labels, claim completeness and abstention gold, plus review adjudication. Stratify by query family and source provider. Test context overflow and generation truncation using admitted R4 adapters. Compare equal eligible corpora and context/latency budgets across vector, graph, hybrid and adaptive. Ablate metadata, source diversity, binding, constrained generation and claim verification separately. Log retrieval/generation timings and measured context/token sizes, cold/warm performance, hardware, peak CPU/RSS when measurable. Keep model identifier and runtime pinned. Count any unauthorized candidate or released claim as a failed run. Exact answers require oracle and release agreement, with no approximate substitution.

The current benchmark does not compare actual unconstrained and constrained generation on the same claims. Broad technical and historical free-form questions, automatic follow-up binding, production provider policy and physical multimodal integration require additional independently scored experiments.
