# CB-2 replay

Use a clean **copy** of the CB-2 scripts in a sibling cb2 directory alongside the unchanged cb1, gb1 and final-research packages. Keep the original measured files intact. Use the [CB-1 application and Python setup](../cb1/METHOD.md) at the recorded revisions. Put the application tide-research folder and its tests on PYTHONPATH. The tested interpreter was CPython 3.12.14 on Windows. No CB-1 JVM dependencies or active databases are needed.

Offline scorecard and checksum verification from the recorded package needs only the standard library.

~~~powershell
python -B verify.py
~~~

For new measurements in the empty script copy run the following. The profile driver builds disposable package copies, produces the experimental combined patch and checks full native row round trips. check.py takes the identifier hunk alone and applies it with git apply in a separate disposable directory. The script directory must contain no previous result files.

~~~powershell
python -B profile_cb.py
python -B check.py
~~~

The AI pilots require the GB-1 local BGE snapshot, Qwen3:1.7b and the two cached public inputs recorded in [G1 datasets.json](../final-research/gap/datasets.json). Set GB_SCRATCH so its parent contains fr-tatqa-dev.json and fr-gap-inputs/hotpot.json. ai.py verifies their SHA-256 pins. Sources are [HotpotQA](https://hotpotqa.github.io/) and [TAT-QA](https://github.com/NExTplusplus/TAT-QA). Do not place raw data or weights into the research tree. BGE_HOME points to the parent of the snapshot hash in ai.json. Keep the pinned Ollama model available on loopback 11434. The reader uses the local chat endpoint with thinking disabled. Confirm the exact model digest in ai.json before replay.

Use isolated dependency paths. Official Python releases graphrag, graphrag-common, graphrag-llm, graphrag-cache, graphrag-vectors, graphrag-storage, graphrag-input and graphrag-chunking were all 3.3.0. Other measured versions include lightrag-hku 1.5.8, nano-vectordb 0.0.4.3, torch 2.14.0 CPU execution, sentence-transformers 5.7.0, numpy 2.5.3, pandas 3.1.2, tiktoken 0.14.0, litellm 1.100.1 and nest-asyncio2 1.7.4. Only the imported dependency subset was provisioned over the existing offline runtime. This is not a full distribution lock or a test of every optional integration. Pre-cache the public cl100k_base and o200k_base tiktoken vocabularies under TIKTOKEN_CACHE_DIR. The initial LightRAG probe used a bare tiktoken encoding and failed on truncate_by_token_limit after a single Microsoft request. The final run uses the official Tokenizer wrapper. The aborted probe is excluded from complete run totals.

~~~powershell
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:DO_NOT_TRACK='1'
$env:LITELLM_LOCAL_MODEL_COST_MAP='True'
$env:PIP_NO_INDEX='1'
python -B ai.py
python -B graph.py
~~~

ai.py records answer hashes and scores without distributing external text. graph.py retains synthetic answers only. The main pilot calls each official context builder with the same raw document pool and top four vector adapter. Basic context uses 3,000 tokens and naive mode uses a 4,000-token total including internal overhead. graph.py creates temporary local stores and separate, longer 512-token generation limits. All model measurements are descriptive. Future reruns can vary.
