# Conversational benchmark methodology v2

24 December 2026. The new corpus contains 15 synthetic projects and 180 cases, 60 each for dev, tuning and held-out. Distinct projects and entities are split by scenario. Question families are stratified across splits, with 12 repeated task patterns. The corpus and separate expectations were frozen before resolver implementation. These are self-authored, programmatically assembled cases with independently reviewable labels and evidence; independent authoring and review are pending. Nested injection text and a hidden colliding resource are present as distractors. True same-identity disagreement and live source withdrawal are exercised separately in regressions.

The manifest is under benchmarks/conversation/corpus-v2. Its SHA-256 entries pin scenarios.json and expectations.json. The runner verifies both before execution. Expectations are used only after running the system. Synthetic ACL decisions determine eligibility before ranking. Cases exercise canonical exact values, acronyms, similar titles, ambiguities, unfamiliar questions, multi-clause decomposition, two-document extraction, follow-up, out-of-scope historical requests and withdrawal. Scenario structure and vocabulary remain narrow. This corpus does not qualify unrestricted natural-language, arbitrary relationships or broad temporal reasoning.

## Reproduce

In tide-research using CPython 3.12 and the project dependencies:

```powershell
python -m benchmarks.conversation.corpus_v2
python -m benchmarks.conversation.evaluate_v2 --partition dev --output benchmarks/conversation/results/v2-dev.json
python -m benchmarks.conversation.evaluate_v2 --partition all --bge ../backend/data/models/models--BAAI--bge-base-en-v1.5/snapshots/a5beb1e3e68b9ab74eb54cfd186867f64f240e1a --output benchmarks/conversation/results/v2-comparative.json
```

Run corpus generation in a scratch copy. It refuses to overwrite existing inputs. Use new result paths after the first execution. Set HF_HUB_OFFLINE=1 and TRANSFORMERS_OFFLINE=1. Cached BGE runs on CPU with two threads and normalized real embeddings. Cosine ranking is in-memory, not Chroma search latency. Hybrid uses rank fusion of lexical overlap and BGE. Three-candidate controls and the complete catalog share the same eligible corpus, verifier and entity grammar; candidate budgets differ. The top-three vector/hybrid controls cache embeddings within a scenario, so raw latency depends on execution order and is not a paired cost comparison.

| Configuration | Correct / 180 | Held-out / 60 | Unsupported releases / 180 |
|---|---:|---:|---:|
| Lexical top three | 76 | 25 | 15 |
| Measured BGE top three | 105 | 36 | 13 |
| Lexical + BGE fusion top three | 78 | 29 | 14 |
| Full scoped catalog + entity-aware R2/R5 | 180 | 60 | 0 |
| Full catalog without continuity | 165 | 55 | 0 |
| Full catalog without multi-clause decomposition | 165 | 55 | 0 |

Zero observed authorization violations in all 1080 runs. Unsupported releases include wrong answer type or citations outside the expected set, including prematurely choosing one candidate from an incomplete ambiguity set. This is not unconstrained claim-level entailment scoring. Correctness requires status, evidence set and expected literal values. Coverage/recall and precision are reported per answerable case; exact envelope guard and revocation are tested independently. Held-out paired scenario-block bootstrap estimates a full-catalog versus BGE slice accuracy difference of 0.40 with a descriptive 95% interval [0.30, 0.517] across five scenario blocks. The comparison conflates catalog completeness and retrieval budget and does not establish superiority or unrestricted coverage.

Both continuity and multi-clause decomposition account for 15 missed cases when removed. Metadata terms and field-aware ordering were tested in the previous controlled pilot; this increment does not isolate metadata, claim verification and evidence diversity under the same corpus. Physical graph-assisted RAG and model-generated open-ended explanations lack a qualified matched baseline; scripted R2 results from the preceding milestone are separate. The final release study needs independently authored graph and multi-entity scenarios, stronger realistic distractors and genuinely held-out natural language, plus matched latency and context budgets.

## Review packet

A teammate can review the two frozen JSON files and compare values, citation sets and refusal labels against the synthetic sources without running the resolver. Review should flag repeated templates, coverage gaps, and lexical leakage from expected fields. No review has been requested through an external channel in this turn.
