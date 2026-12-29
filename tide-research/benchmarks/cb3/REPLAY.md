# CB-3 replay

Use research 1df192cff22296d3486f34d0c023646bd7583b6f and the separate clean application at d48e4a3028c49d52b6aedef42f987120929e05a9. The [CB-2 instructions](../cb2/REPLAY.md) give package versions, public input routes and environment settings. Follow [GB-1](../gb1/REPLAY.md) for Graphiti v1.0.1 at 946db6bd543ae45aa657bf855afd8d8a64ef1e16, offline BGE, Zulu 25 and Neo4j 2026.11.0. The isolated Python 3.12.14 runtime needs the CB-2 wheels ahead of the older vendor path, Graphiti's source checkout, the integration tide-research and backend folders. No additional install was performed for CB-3.

Set GB_SCRATCH to a disposable directory whose parent holds the G1 public files, BGE_HOME to the offline snapshot parent, NEO_CACHE to the local GB-1 JVM and library root, TIKTOKEN_CACHE_DIR to the existing tokenizer cache, HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, GRAPHITI_TELEMETRY_ENABLED=false, POSTHOG_DISABLED=true, DO_NOT_TRACK=1, PIP_NO_INDEX=1 and LITELLM_LOCAL_MODEL_COST_MAP=True. UUIDs, timings and extraction can vary. Never mix results from different attempts.

For recorded evidence verification use the original layout and public inputs. Only local file reads and standard library modules plus the sibling GB-1 harness are needed. Do not use Python optimization flags.

~~~powershell
python -B protocol.py
python -B report.py
python -B costs.py
python -B verify.py
~~~

For a new run copy the scripts into a clean disposable cb3 folder with the same sibling relationships. Use an empty working directory for results. Run each program from that copy. The scripts write checkpoints and can overwrite prior files. Confirm Ollama is local on 127.0.0.1:11434 and Qwen3:1.7b has digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7. BGE-base-en-v1.5 snapshot a5beb1e3e68b9ab74eb54cfd186867f64f240e1a, CPU two threads. Use an isolated host with JVM temp access. The benchmark graph uses a temporary local home and a randomly authenticated ephemeral Bolt endpoint. Do not point it at an operational database.

~~~powershell
python -B protocol.py
python -B native.py
python -B native.py --lex
python -B episodes.py
python -B matched.py
python -B hybrid.py
python -B report.py --create
python -B costs.py --create
~~~

Use serial execution for replay. The recorded lexical and Graphiti processes overlapped. The two official shared-index modes import the original CB-2 context adapters and the same encoder. All groups are isolated for retrieval. Index creation on the controlled graph paths uses original texts in ordinal sequence. The conventional retrieval and V3 controls are experimental harnesses. No production grant or release is implied.

Raw JSON contains score indicators, prediction SHA-256 values, visible/cited ordinals, timings and usage rather than question texts or model transcripts. Offline recomputation verifies integrity, keys and arithmetic. It cannot independently rejudge discarded prose or model reasoning. Verify the input digests before recomputation. The manuscript inventory covers published evidence and this supplement only. Alen's independent material is not an input.
