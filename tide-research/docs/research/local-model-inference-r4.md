# R4 · Local model infrastructure

R4 adds an isolated Python model runtime and a reproducible local benchmark. Phase 2 requires local models behind bounded, authorization-aware interfaces, with retrieval and inference latency measured separately. The experimental package consumes the existing TIDE and adaptive planner research types. [Phase 2 master](../../../docs/phase%202/AEKOS_Phase2_Master_Technical_Specification_v2.0.docx) · [R2 planner architecture](adaptive-planner-architecture.md)

## Repository alignment

- The Phase 1 chat route assembles authorized connector results, optional repository-scoped graph context and a prompt, then uses `OllamaService.generate` through `POST /api/generate` in non-streaming mode. The older `ChatService.BaseLLMProvider` is a separate prompt/context stub. The LangChain reference is a placeholder and the backend requirements contain no LangChain dependency. [Phase 1 chat](../../../backend/api/chat.py) · [Existing Ollama service](../../../backend/llm/ollama_service.py) · [Chat service interface](../../../backend/services/chat_service.py) · [Backend requirements](../../../backend/requirements.txt)
- `BGEEmbeddingService` already provides normalized query and batch embeddings through sentence-transformers. The model name and cache are supplied via the backend runtime. Scoped Chroma retrieval takes its existing embeddings and filters by permitted connector scope. R4 wraps `embed` and `embed_many` without reimplementing encoding, and uses the independent R3 evidence judgments for the model pilot. [Existing BGE service](../../../backend/embeddings/bge_embeddings.py) · [Lazy model setup](../../../backend/services/knowledge_runtime.py) · [Scoped search](../../../backend/services/semantic_search_service.py) · [R3 benchmark](adaptive-retrieval-benchmark.md)
- The research Ollama adapter uses the same server and installed HTTP library through `/api/chat` to obtain chat history, image inputs, structured format, streaming and usage support. Runtime inventory uses `/api/version`, `/api/tags` and `/api/show`. The research code has no production imports pointing at it. [Ollama chat API](https://docs.ollama.com/api/chat) · [Local model inventory](https://docs.ollama.com/api/tags) · [Model metadata](https://docs.ollama.com/api-reference/show-model-details)

## Provider and compatibility contracts

| Port | Capabilities and result | R4 verification |
| --- | --- | --- |
| Language | `GenerationRequest.text` and typed chat messages, completion, optional JSON Schema, streaming, bounded repair, usage and metrics. | The configured Ollama endpoint timed out. Chat, structured output and NDJSON were exercised with in-memory HTTP transports. |
| Vision-language | The chat port accepts typed inline images, optionally several, with declared limits. Image kinds cover page, chart, diagram, flowchart, table and keyframe. Structured observations use the same schema validation. | Tested through synthetic PNGs and mocked Ollama responses. Real VLM inference unavailable. |
| Embedding | Query and document batch methods, model tag/revision, per-message and aggregate token checks, dimensions and finite components. | BGE ran locally on CPU. The adapter used the tokenizer to enforce the loaded model’s 512-token context and verified 768 dimensions. |
| Reranking | Injected batch scorer returns finite scores tied to the caller's original versioned `Evidence` objects. Ties sort by a stable source/version/resource/evidence/locator key. | Tested with an injected scorer. No locally verified reranking model. |
| Native tool calls | A capability value exists for future negotiation. A generated structured tool-shaped suggestion is ordinary untrusted data. | Native tool-call execution is unavailable. The Ollama adapter rejects unsolicited tool-call payloads. |

`ModelId` binds provider, explicit tag and expected revision or digest. `ModelConfig` supplies declared operations, context, device, quantization policy, dimensions and estimated costs. `Probe` separates runtime-advertised support from successful functional checks. On Ollama, completion metadata plus the API contract indicate possible streaming and format support. An observed API success is required to claim verification for those operations. `Registry.record` rejects a success with a mismatched identity or digest. Ollama inventory lists local tagged, nonzero-size digest-backed artifacts. Before generation it checks the exact configured tag and reports a typed missing model, incompatible metadata or unavailable runtime. Names alone carry no capability guarantee.

Model settings use the versioned JSON file `r4-model-config-v1`. Enums serialize to their string values, timings are integer nanoseconds, memory is bytes, and unknown counters serialize as null. Structured schemas have versioned application-owned identifiers and JSON Schema documents. Internal prompt, image, evidence and result objects carry deliberately redacted representations. Cross-process serialization of evidence must use the existing authorized TIDE/planner boundary. The runtime does not derive policy or change temporal context. [Contracts](../../model_runtime/contracts.py) · [Model registry](../../model_runtime/registry.py) · [Pilot configuration](../../benchmarks/models/config-v1.json)

## Hardware-aware selection

Discover host RAM with an OS memory reading and NVIDIA memory through `nvidia-smi` when available. A GPU inventory observation and a provider's device capability are separate. The registry intersects declared capabilities with runtime observations and checks local execution, context, modality, approved quantization, latency limits and the free memory on a compatible device. Unknown memory or a latency estimate required by an explicit limit excludes a candidate. A known latency ranks ahead of an unknown one when a price is active. Surviving known-cost candidates rank by utility points minus price times estimated latency in ms, with stable model and device ties. Scoring cannot override a failed gate. Reserve capacity against a fresh snapshot before future concurrent serving. The free-memory reading can change immediately, and provider errors remain possible.

For a single-device estimate at context $T$, R4 computes

$$
\widehat M(T)=\left\lceil (\max(W_{\mathrm{cfg}},W_{\mathrm{obs}})+K T+R)(1+h)\right\rceil.
$$

$W$ accounts for weights, $K$ is the configured cache bytes per context token, $R$ covers runtime overhead and $h$ is safety headroom. For decoder attention with $L$ layers, $H_{KV}$ key/value heads and head size $d$, a first-order cache estimate per sequence is $L H_{KV} d T(b_K+b_V)$ using bytes per key or value element. Batch/concurrency, runtime allocation, alignment, visual preprocessing, activation workspaces and offloading change that estimate. BGE encodes independent inputs and has no persistent autoregressive KV term in the pilot estimate. Its configured runtime allowance is an assumption. The observed process-wide peak is separate. Registry selection costs $O(M\log M+MD)$ for $M$ model records and $D$ observed devices, with $O(M+D)$ auxiliary data including explanations.

## Prompt, image and streaming boundaries

The context builder counts messages, explicit framing, configured image tokens and an output reservation against the smaller declared and observed model window. It distinguishes a caller tokenizer from an Ollama UTF-8 byte proxy with framing overhead. The byte proxy is a planning estimate. The adapter checks the runtime's reported prompt count after generation and suppresses a successful result if the context limit was exceeded. Optional ranked evidence is included as whole serialized data records in priority order, with omitted identities retained. Required evidence that does not fit yields a typed failure. The direct exact path returns the full native exact result object with no generation context and no witness truncation.

The pilot image format is bounded non-interlaced 8-bit RGB/RGBA PNG. Validation checks the signature, dimensions, chunk CRCs, permitted structure and bounded decompressed rows. A typed locator accompanies each source reference locally and the provider receives only validated inline image bytes. The adapter resolves neither file paths nor URLs. Alen should supply trusted versioned derivative bytes and locators for PDF pages, images and frame derivatives. This prototype does not perform extraction or accept arbitrary image containers.

The streaming interface is a pull iterator. It emits start, text deltas or structured byte progress, optional usage updates and one terminal completion, cancellation or failure. Early rejection can produce a terminal event directly. NDJSON framing has per-frame, total-wire, frame-count and accumulated-output bounds. Consumer pace controls further reads. Closing the iterator closes the HTTP stream, and cancellation is checked between reads and after each yielded delta. In-flight blocking reads return on the underlying idle timeout, so cancellation is cooperative. No partial response, disconnection or length stop produces a completed result. First visible text time is measured from request start, including local metadata preflight. It is a client-side TTFT proxy and differs from provider decode duration and total generation latency. Non-streaming responses have no TTFT measurement. [Ollama NDJSON streaming](https://docs.ollama.com/api/streaming)

Structured output is parsed strictly, rejecting duplicate object members and nonfinite numbers, and validated locally with Draft 2020-12. Schema documents are bounded, trusted application configuration. External schema reference resolution is disabled. The request may reserve up to two repair attempts. The adapter sends the original inputs plus a fixed repair instruction and excludes the invalid candidate from the prompt. Attempts share the deadline, input/output token ledger and output byte cap. Missing usage stays unknown in telemetry and charges the conservative reservation to admission. Shape validation does not establish factual accuracy, source support or tool permission. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

Context assembly sorts $B$ evidence blocks in $O(B\log B)$ plus serialization and counting. Stream handling takes linear framing work in the bounded wire payload, plus schema validation and bounded output storage. Reranking adds $O(N\log N)$ ordering for $N$ candidates after scoring. Encoder, model and schema evaluation costs depend on their implementations and input lengths.

## Security and integration

The HTTP adapter permits bare loopback URLs, pins the localhost spelling to loopback, ignores proxy environment settings and does not follow redirects. A local endpoint could still front a remote model. The adapter therefore requires explicit offline-runtime attestation before prompt dispatch, validates the pinned local artifact and rejects advertised remote models. Ollama's local-only option requires operator verification on the server. R4 made no host configuration changes. Logs and typed failures omit raw input, model output, tokens used as credentials, images, locators and provider error bodies. URLs with embedded credentials are rejected. A trusted worker and OS isolation remain responsible for native memory failures and genuinely interruptible execution. [Ollama offline configuration](https://docs.ollama.com/faq)

Antony's future boundary must authorize source evidence and model use before prompt assembly and seal eligible responses again at dispatch. Internal text chunks cannot bypass release policy or claim verification. Arnold supplies certified temporal and structured evidence and scope. Alen supplies authorized multimodal derivatives with versioned locators. Abhishikth owns model adapter selection and evaluation. R2 can use model capability, metered latency and token reservations for eligible ranked retrieval and synthesis. Structured requests can return fresh exact results directly. Vector inputs need a compatible embedding revision and index, and a reranker merits budget only when validated evidence quality improves. A local model receives no direct filesystem, shell, database or network tool privileges.

Preserve the R3 regressions `watermark/producer`, `floor-safety/threshold`, and `identity-broker/claim`. A future query-aware reranker should score authorized candidate evidence while preserving its original version identity. A separate support-judgment schema can identify which versioned evidence supports, contradicts or leaves a claim unresolved. Scores are rankings and require empirical calibration for confidence. Use development/tuning judgments and a new blinded held-out split for claims about improvement. [R3 failure results](adaptive-retrieval-benchmark.md)

## Benchmark and quantization

Run from `tide-research` using the existing workspace Python and backend dependencies. The pilot uses a local filesystem cache with offline flags, reuses BGE, and evaluates normalized embedding rankings over the R3 scoped 17-document corpus. Scope is applied before scoring. It records model load, first query, document batch and warm query samples separately. The run processes 12 independently authored R3 questions three times. It exports settings, model revision, device, measured times, observed coverage, source hashes and unavailable operations outside the test cache. Benchmark prompt and image inputs are synthetic. [Runner](../../benchmarks/models/__main__.py) · [Persistent measured manifest](../../benchmarks/models/results/r4-local-pilot.json)

```powershell
python -m benchmarks.models --config benchmarks/models/config-v1.json --output benchmarks/models/results/r4-local-pilot.json
```

Weight quantization reduces representation width from $b$ bits to a smaller width and an ideal weight payload scales as $Pb/8$ for $P$ parameters. Real payloads include scales, metadata, padding and layers at mixed precision. Quantization can reduce memory bandwidth and memory pressure. Runtime dequantization and kernel support can offset throughput gains. Approximation error can change decisions, especially for borderline, structured or visual tasks. KV cache precision is a distinct setting. Ollama documents f16 and cache quantizations q8_0 and q4_0 under supported Flash Attention configurations. No such setting was applied during R4. [Ollama KV cache options](https://docs.ollama.com/faq#how-can-i-set-the-quantization-type-for-the-kv-cache) · [Ollama context allocation](https://docs.ollama.com/context-length)

No two compatible tagged variants of one generative model were verified. A future controlled comparison must pin the base model, variants and licensing, CPU/GPU placement, prompt and seed, decoding limits and temperature, output schema and context lengths. Alternate trial order across unloaded and warm runs. Report load time, TTFT, generation throughput and peak RAM/VRAM plus instruction accuracy, valid structured outputs and evidence-grounding. Use the same authorized fixtures, paired observations and output token accounting. For VLMs add labeled image QA, diagram and table checks with source regions. Hardware fit and speed alone cannot establish model quality.

### Measured run

| Observation | Result |
| --- | --- |
| Host | Windows 11, eight logical CPUs, 7.44 GiB RAM with 1.98 GiB free at discovery. GTX 1650, 4 GiB VRAM with 3.84 GiB free, driver 555.97. Installed Torch 2.14.0 CPU build, two Torch threads used. |
| Model | `BAAI/bge-base-en-v1.5`, revision `a5beb1e3e68b9ab74eb54cfd186867f64f240e1a`, float32, 437,955,512 bytes of cached weights. sentence-transformers 5.7.0, 768 dimensions, 512-token limit. |
| Startup and document batch | Model load plus imports 16.41 s wall, first query 217.8 ms wall, 17-document batch 1.90 s wall. Batch tokenizer count was 366. |
| Warm embeddings | 36 queries, zero failures. Wall latency 188.8 ms P50 and 212.8 ms P95. Process CPU 375.0 ms P50 and 437.5 ms P95. Query token counts ranged from 13 to 17. |
| Scoped evidence quality | Recall@3 and top-1 hit rate both 1.00, precision@3 0.333 on 12 scoped questions with one relevant document each. The benchmark scores embedding-derived rankings without measuring Chroma or answer synthesis. |
| Memory and enforcement | Process peak resident/working set 851.9 MiB including imports and model. Estimated selection fit was 1.45 GiB from the configured allowance and 25% headroom. The over-context and pre-cancelled real-adapter checks returned their expected typed failures. |
| Unavailable measurements | Configured `qwen3:1.7b` timed out at loopback discovery. There was no verified Ollama version, LLM or VLM generation, TTFT, generation throughput, reranker inference, inference peak VRAM or paired quantization experiment. |

The pilot explicitly loads the cached CPU BGE configuration before measuring it and records an example hardware selection afterward. Warm samples are repeated measurements of the same 12 queries. Process CPU sums work across threads. These are local embedding and document-relevance measurements on the stated corpus. [Raw observations and configuration](../../benchmarks/models/results/r4-local-pilot.json)

### Verification

From the repository root, use the workspace Python 3.12 executable and the workspace dependency path. The commands below abbreviate that interpreter as `python`.

```powershell
$env:AEKOS_R4_LIVE = '1'
python -m pytest -q -rs --strict-config --strict-markers tide-research/model-tests -o cache_dir=.pytest_cache/r4-model-tests
python -m pytest -q -rs --strict-config --strict-markers tide-research/benchmarks/adaptive/tests tide-research/planner-tests tide-research/tests -o cache_dir=.pytest_cache/r4-regression
python -m pytest -q backend/tests -o cache_dir=.pytest_cache/r4-backend --basetemp <unique-test-root>
git diff --exit-code 8bf84f9 -- backend frontend docker
```

- Model suite **49 passed, 1 skipped**. The passes include 48 contract checks and one live BGE integration. Live Ollama was skipped after the timeout.
- Existing suites **19 benchmark, 52 planner and 111 TIDE passed**. Four AT01 lanes still require the real ledger, policy or independent oracle.
- Backend **166 passed** using the documented disposable SQLite URL, test-only JWT signing key and a unique pytest base directory. The existing Starlette/httpx deprecation warning appeared.
- Phase 1 tree parity passed. The existing exact evaluator and R2 planner trees matched the checkout, and the R3 replay manifest fingerprints still matched. [Isolated regressions and AT01 dependencies](../m1-5-at01-readiness.md)

R4 is ready for constrained multimodal adapter tests using validated images and typed observations. Real multimodal readiness requires an installed, approved VLM, Alen's real artifact/locator adapter and Antony's scope and release checks. The next independent milestone is an evidence-support fixture suite and reranking/claim-validation cost harness using new development/tuning labels and the frozen R3 canaries. Full M1, AT01, M2 and formal M3 remain gated.
