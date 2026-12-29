# Semantic integration review · controlled evidence only

Uncommitted supplement to [CB-3](../cb3/README.md) at efda0ef29bb133284d3eb0a7b8f0941441afdff8. Application paths below refer to d48e4a3028c49d52b6aedef42f987120929e05a9. All inputs are public or synthetic. No server, ledger, account or production dispatch was configured.

## Claim and evidence matrix

|Claim|Evidence|Boundary|
|---|---|---|
|Text survived both extraction routes|[audit](audit.json) compares 266 SHA-256 triples from 31 corpora, all equal|Already textual protocol inputs. No validation of original PDF layout or OCR|
|The native compiler stopped before entity lookup|All 60 [replayed](audit.py) statuses matched [published rows](../cb3/native.json). Three successful policy checks each, zero bindings and answer reads|Controlled scope only. An empty reads list means no selected contributors, even though the catalog was restored|
|Explicit statements can be recovered within a fixed grammar|[extract](extract.py) and [offline checks](verify.py) reconstruct 6/6 inputs from 21 assertions with source, page, character offsets and digest|In-sample round trip. No independently annotated extraction accuracy or inferred observation clock|
|Local model proposals failed strict validation|[six raw replies](proposals.json), zero of six matched an individual kind and exact sentence|Combined statements, date rewriting or incorrect types. No model assertion promoted. No claim about general reasoning|
|Typed V3 operators work for a separate synthetic connector fixture|[Three records](controlled.json) passed identity, role ID, timestamp, value, unit and reference checks. Nine exact answers with ordered source IDs. [Nine negative controls](negative.json)|Single source in memory. No business-query score improvement, snapshot certificate, durable publication or recipient dispatch|
|Larger-model effect remains unknown|Owner configuration pending. Zero remote calls|No equivalence or ranking claim|

## Failure attribution

CB-3 native.ingest wrote UTF-8 text, called backend/services/attachment_worker.py text_rows, then captured document Records with empty metadata via tide-research/intelligence/knowledge.py Item.capture. The fixture's p1/g1 and r1 are request-local labels. There was no semantic materialization, certified publication or release. The independent pilot run is a second extraction check only.

In tide-research/intelligence/knowledge_plan.py compile_question, the fallback STOP handled six history, six relationship, three numeric, three missing, three ambiguous, 20 Hotpot and ten TAT questions. knowledge_execution.py acquire maps STOP to missing. The remaining six historical correction prompts and three closure arithmetic prompts contain “after” and hit the temporal guard. The arithmetic cases illustrate overbroad routing. Dates phrased outside that grammar can also fall through. No temporal query executed. Missing is neither verified absence nor evidence of a policy denial. Six unknown/ambiguous questions appropriately received no answer, without establishing the distinction. The evaluator preserved the original zero exact answers.

Metadata alone cannot repair this result. The compiler lacks the ownership, manager join, remaining-ticket arithmetic and general question forms. Named quantities and dependency targets currently require commits. Table operations require a native snapshot. Do not relabel documents or infer coverage. The controlled parser checks explicit Ownership identifiers, distinguishes memo dates and stated effective dates, retains old and new names, ticket events and unresolved committee language. It stores each occurrence separately in source order without resolving contradictions, collapsing witnesses or computing a current balance. Dates do not establish transaction time. It does not generate TimeBasis, TIDE facts or certified histories.

backend/graph/github_ingestion.py uses knowledge/normalizers.py. Its COMMITTED edge uses author_id, so it cannot establish the distinct committer. [Controlled adapter](controlled.py) uses the pure connector transformation, canonical SourceIdentity, projection and storage IDs, and in-memory graph normalization. It retains both provider roles and times directly. A strict synthetic message grammar accepts only integer ms and explicit scoped SHA references. Missing edges imply no traversal. The graph has five entities and six relations. Dependencies are explicit message assertions. No graph database writes. Actual knowledge_execution.execute resolves scoped records, calls entity_conversation.verify_field for metadata and rechecks proof contributors. Test policy uses the fixture catalog only. The denial controls cover missing contributor access, foreign tenant, mixed generation, incomplete path, withdrawal, ambiguous alias, invalid unit suffix, duplicate quantity and dangling reference.

## Cost accounting

|Run|Wall s|Client CPU s|Peak MiB|Calls|Input / output tokens|
|---|---:|---:|---:|---:|---:|
|Offline trace including second physical pass|5.959|4.031|43.37|0|0 / 0|
|[Initial incomplete grammar](initial.json)|14.578|0.531|34.08|6|744 / 317|
|Corrected grammar and proposal pass|7.291|0.531|33.91|6|768 / 366|
|Synthetic connector through nine answers|1.643|1.141|44.93|0|0 / 0|
|Same process through additional negative checks|1.674|1.172|44.93|0|0 / 0|

Last two rows overlap. Timers start at CB-3 common initialization and end before final JSON write. They include setup after that point, exclude interpreter startup and separate Ollama resource usage. No persistent indexing. Trace native ingestion 2.014 s, independent pilot 2.401 s, queries 0.064 s. Initial grammar omitted the final no-additions clause and recognized nine assertions. Initial model HTTP time 13.850 s, no accepted proposals. Corrected run physical 42.24 ms, model requests 6.519 s and validation 9.18 ms. The prompt also added the missing category. Cache and load state uncontrolled. Synthetic connector and graph 1.091 ms, physical 4.063 ms, validation 0.636 ms, capture 0.565 ms, nine executions 19.408 ms. Single observations, no speed inference.

## Model handover

Local Ollama 0.40.25 qwen3:1.7b digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7. [Frozen costs](../cb3/costs.csv) include 420 reader calls, 189861 input and 5483 output tokens, plus 63 recorded auxiliary calls with 62280 input and 30762 output tokens. Unreported cancellation costs unknown. See [shared work](../cb3/allocations.csv). Keep [CB-3 limitations](../cb3/METHOD.md).

|Reader path|Local matches|4B|
|---|---:|---|
|Lexical|31/60|Pending|
|BM25|34/60|Pending|
|BGE|28/60|Pending|
|Fusion|32/60|Pending|
|Microsoft basic|30/60|Pending|
|LightRAG naive|27/60|Pending|
|Graphiti RRF with two write timeouts|12/30|Pending|
|LightRAG hybrid|12/30|Pending|

Antony must provide approved scope and profile path for the Mac, verified HTTPS origin, CA, hostname, client authentication, exact runtime and model digests, retention and replay controls per application tide-research/docs/research/remote-inference-windows.md and v3-task3-qualification.md. Neither qwen3.5:4b-mlx nor optional qwen2.5-coder:7b availability is confirmed. No remote contact. After admission use public/synthetic inputs only. For each arm regenerate context once, freeze its ordered bytes and compare both readers on that identical context, original 8000-character limit, 4096 context, seed 17, temperature zero and 112 output cap. Existing result IDs cannot prove byte parity. Rerun local paired controls separately from published scores. Keep labels in scoring only. Compare extraction separately on the same messages and validation rules. Full ingestion comparisons require independent clean indexes with all failed writes, retries, tokens and startup charged. Keep graph arms on the 30-case subset.

## Review and reproduction

Follow [CB-3 prerequisites](../cb3/REPLAY.md) including the public G1 hashes and application PYTHONPATH. Use Python 3.12 with assertions from this directory. Run python -B verify.py for recorded checks. In a scratch copy run python -B audit.py and python -B controlled.py for fresh execution. Only python -B extract.py calls local Ollama. Reruns overwrite corresponding observations. Verify recorded data first. The pilot requires local Git object e3b48ea45a6c49ddb05e799682ae53a3cf31f4ba. [pilot.py](pilot.py) extracts only its Python module into temporary storage. Alen's docs/m1-9-5d2-final-handover.md limits this review to single-account UTF-8. Keep OCR, GPU and cross-account execution withheld pending qualification including B-SEC/B-BROKER.

Both [independent patches](../cb3/PATCHES.md) passed separate git apply --check against the application root. GB-2 statistics require coordinated offline writer access and drift review. CB-2 identifier validation improves some decoding measurements and regresses some full reads. Neither installed. Arnold's source-qualified coverage, instance identity, trusted observation lineage and native witnesses remain necessary. Antony's contributor authority and recipient-bound release remain required. Preserve Q-C1, C-02, C-09 guards and existing release restrictions. A bounded document compiler with explicit source bindings would still require contract review before integration.

## Manuscript text

Across 60 raw-text questions, the controlled V3 route returned no exact business answers. Replay localized every stop to query compilation and early execution despite lossless text recovery. A constrained grammar recovered explicit assertions from six synthetic memos, while none of six local model proposals satisfied exact statement validation. A separate three-commit synthetic connector fixture supported nine deterministic operations with matching citations. These observations distinguish operator capability from end-to-end semantic coverage. They establish neither general extraction accuracy nor a stronger-model effect.
