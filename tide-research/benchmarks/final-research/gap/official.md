# Baseline feasibility and literature record · 26 December 2026

No official baseline QA score was obtained. The following are prospective reproduction steps for a separately approved, isolated environment with synthetic or public inputs. No remote model calls, downloaded weights or service changes are part of G1. Record tool and model digests, corpus hashes, prompt configuration, truncation, index time, tokens, retries, query costs and failures before comparing outcomes.

## GraphRAG

The [original paper](https://arxiv.org/abs/2404.16130) addresses corpus-level sensemaking through entity graph construction, community summaries and query-time synthesis. See the [v3.3.0 release](https://github.com/microsoft/graphrag/releases/tag/v3.3.0), [package dependencies](https://github.com/microsoft/graphrag/blob/v3.3.0/packages/graphrag/pyproject.toml) and [CLI guide](https://microsoft.github.io/graphrag/get_started/). Observed main 9f837908c0cac04e3673f52db5f64800ac1cadb9. Use the release tag for reproduction. The release tree inspected was 5faaaf4f5685fa2056fa8c3bf9342cb089f2942f.

Use Python 3.12 in a separate environment. The package requires its own LLM, vector, storage and native graph dependencies. No installation or qualified structured extraction, summarization and compatible embedding service pair is present. Local BGE vectors and a schema-constrained Qwen trial do not qualify those interfaces. Budget complete reindexing per eligible view, entity extraction and summaries before query costs. Apply an explicit spend cap before indexing.

```bash
python -m pip install graphrag==3.3.0
mkdir isolated-graph && cd isolated-graph
graphrag init
# Configure approved providers interactively, verify settings, place scoped .txt files under input/
graphrag index
graphrag query "What themes recur across the collection?"
```

Verify the generated search configuration and log the method. Require an independent global-summary rubric alongside a separately scored matched evidence task. B3 traverses fixture dependency IDs. It has no learned extraction or community synthesis.

## LazyGraphRAG

The [Microsoft Research description](https://www.microsoft.com/en-us/research/blog/lazygraphrag-setting-a-new-standard-for-quality-and-cost/) moves expensive relevance assessment and evidence synthesis toward query time with a relevance budget. See [upstream discussion](https://github.com/microsoft/graphrag/discussions/1490). No verified runnable Microsoft LazyGraphRAG release or invocation identified in that version. No release path matched the following discovery check. This limited negative search cannot establish absence from every service or branch.

```bash
git clone --depth 1 --branch v3.3.0 https://github.com/microsoft/graphrag.git
git -C graphrag ls-tree -r --name-only HEAD | grep -Ei 'lazy_?graphrag|lazy_graph'
```

Obtain a publisher-identified implementation, version, corpus preprocessing, model stack, query budget and scoring protocol before scheduling it. Fast indexing, DRIFT and third-party namesakes get no official credit.

## Adaptive-RAG

The [NAACL paper](https://aclanthology.org/2024.naacl-long.389/) learns routing across no retrieval, single retrieval and iterative retrieval. Follow the [authors' repository at the inspected revision](https://github.com/starsuzi/Adaptive-RAG/tree/0c88670af8707667eb5c1163151bb5ce61b14acb) and [requirements](https://github.com/starsuzi/Adaptive-RAG/blob/0c88670af8707667eb5c1163151bb5ce61b14acb/requirements.txt). B5 is a fixed prefix switch. The installed Python 3.12 and Torch 2.14 stack differs from the authors' Python 3.8, Torch below 2 and pinned Transformers stack. Require a separate CUDA environment, Elasticsearch 7.10.2 (7.9.1 Python client), corpus and index storage, FLAN-T5-XL and trained T5-large classifier. The authors expect 5,233,329 HotpotQA documents. The small distractor sample cannot substitute. Neither model is available here.

Prospective Linux XL track, with an isolated Elasticsearch server on loopback 9200. Use the authors' data layout and extraction instructions. Run each server in its own shell.

```bash
git clone https://github.com/starsuzi/Adaptive-RAG.git
cd Adaptive-RAG
git checkout --detach 0c88670af8707667eb5c1163151bb5ce61b14acb
python3.8 -m venv .venv
source .venv/bin/activate
python -m pip install torch==1.13.1+cu117 --extra-index-url https://download.pytorch.org/whl/cu117
python -m pip install -r requirements.txt
bash ./download/processed_data.sh
bash ./download/raw_data.sh
python processing_scripts/subsample_dataset_and_remap_paras.py hotpotqa dev_diff_size 500
python retriever_server/build_index.py hotpotqa
uvicorn serve:app --port 8000 --app-dir retriever_server
MODEL_NAME=flan-t5-xl uvicorn serve:app --port 8010 --app-dir llm_server
for SYSTEM in ircot_qa oner_qa nor_qa; do
  bash run_retrieval_dev.sh "$SYSTEM" flan-t5-xl hotpotqa 8010
  bash run_retrieval_test.sh "$SYSTEM" flan-t5-xl hotpotqa 8010
done
# Install authors' supplied classifier data.tar.gz in the documented layout first
(cd classifier && bash ./run/run_large_train_xl.sh)
python ./classifier/postprocess/predict_complexity_on_classification_results.py
python ./evaluate_final_acc.py
```

The last two aggregation commands require the corresponding upstream result files for configured tracks. Run remaining datasets and models per README before claiming a full replication. Confirm file paths, model caches, CUDA memory and release availability in that environment. No wall-time, monetary cost or model quality is imputed.

## External evaluation provenance

- [TAT-QA paper](https://aclanthology.org/2021.acl-long.254/) and [official metric](https://github.com/NExTplusplus/TAT-QA/tree/870accc41953dcde885aabeb963d94aabdc0fbc3). The supplied parent table eliminates retrieval errors. Keep the original scale and multiple spans. Score original answer objects using TaTQAEmAndF1.
- [HotpotQA](https://hotpotqa.github.io/) via [the dataset mirror](https://huggingface.co/datasets/hotpotqa/hotpot_qa). A complete set of supporting titles is a weaker criterion than sentence selection and answer correctness.
- [TimeQuestions](https://exaqt.mpi-inf.mpg.de/) development metadata only. Attribute the authors under CC BY 4.0. Temporal language and valid-time facts alone cannot test historical transaction visibility.
- [FR1 related work](../references.md) covers retrieval, provenance, time, incremental views and authorization. No priority claim follows from this scoped review.
