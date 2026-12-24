"""Reproducible scorer for conversation-v2. Labels enter only after execution.

Top-three controls intentionally lack full ambiguity coverage. Adaptive runs
inspect the bounded catalog. These are comparisons of those budget choices,
not estimates of the isolated effect of adaptive routing.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter_ns

from intelligence.entity_conversation import Record, answer_turn, lexical_order
from tide.model import AuthorizationContext, Principal

ROOT = Path(__file__).parent / "corpus-v2"
AUTH = AuthorizationContext(Principal("controlled-research", "reader"), 0)


def load_inputs():
    manifest = json.loads((ROOT / "manifest.json").read_bytes())
    inputs = {}
    for name, expected in manifest["sha256"].items():
        data = (ROOT / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Frozen corpus mismatch: {name}")
        inputs[name] = json.loads(data)
    return manifest, inputs["scenarios.json"], inputs["expectations.json"]


def records_for(scenario, case):
    return tuple(Record(row["id"], row["id"], "frozen-fixture", scenario["id"], scenario["repository"],
                        row["kind"], row["title"], row["text"], row) for row in scenario["records"]
                 if not case.get("withdraw") and row["id"] != "concealed"
                 and (row["id"] != "collision" or case.get("extra") == "collision"))


def run(scenarios, embed=None):
    rows = []
    for scenario in scenarios:
        cache = {}
        for case in scenario["cases"]:
            records = records_for(scenario, case)
            allowed = frozenset(record.resource for record in records)

            def policy(auth, keys, facts):
                return auth == AUTH and keys <= allowed and not facts

            question = case["question"]
            modes = ["adaptive", "lexical-slice", "adaptive-no-continuity", "adaptive-single-clause"]
            if embed:
                modes += ["vector-slice", "hybrid-slice"]
            for mode in modes:
                start = perf_counter_ns()
                candidates = records
                if mode == "lexical-slice":
                    candidates = tuple(lexical_order(question, records)[:3])
                elif mode in {"vector-slice", "hybrid-slice"} and records:
                    lexical = {r.document_id: i for i, r in enumerate(lexical_order(question, records))}
                    if question not in cache:
                        cache[question] = embed(question)
                    query = cache[question]

                    def similarity(record):
                        key = ("document", record.document_id)
                        if key not in cache:
                            cache[key] = embed(record.title + " " + record.text)
                        return sum(a * b for a, b in zip(query, cache[key], strict=True))

                    vector = sorted(records, key=lambda record: (-similarity(record), record.document_id))
                    if mode == "hybrid-slice":
                        ranks = {r.document_id: i for i, r in enumerate(vector)}
                        vector = sorted(vector, key=lambda r: (-(1/(60+ranks[r.document_id]) +
                                                                  1/(60+lexical[r.document_id])), r.document_id))
                    candidates = tuple(vector[:3])
                text = question.split(" and who ", 1)[0] if mode == "adaptive-single-clause" else question
                result = answer_turn(text, candidates, AUTH, policy,
                                     previous=case.get("previous") if mode != "adaptive-no-continuity" else None)
                rows.append(dict(case=case["id"], split=scenario["split"], mode=mode, status=result.status,
                                 answer=result.text, citations=list(result.documents),
                                 candidates=[r.document_id for r in candidates], routes=list(result.routes),
                                 elapsed_ns=perf_counter_ns()-start,
                                 authorization_violation=not set(result.documents) <= allowed))
    return rows


def score(rows, labels):
    expected = {label["id"]: label for label in labels}
    for row in rows:
        label = expected[row["case"]]
        qrels = set(label["sources"])
        returned = set(row["citations"])
        candidates = set(row["candidates"])
        # Exact labels compare status and citations as well as literal values.
        row["expected_status"] = label["status"]
        row["expected_citations"] = label["sources"]
        row["completeness"] = (sum(value in row["answer"] for value in label["values"]) / len(label["values"])
                               if label["values"] else None)
        row["citation_match"] = qrels == returned
        row["retrieval_recall"] = len(qrels & candidates) / len(qrels) if qrels else None
        row["retrieval_precision"] = len(qrels & candidates) / len(candidates) if candidates and qrels else None
        row["unsupported_release"] = bool(returned - qrels) or (
            bool(row["answer"]) and row["status"] != label["status"])
        row["correct"] = (row["status"] == label["status"] and row["citation_match"]
                          and row["completeness"] in (None, 1))


def summarize(rows):
    return {mode: dict(n=len(group), correct=sum(r["correct"] for r in group),
                       unsupported=sum(r["unsupported_release"] for r in group),
                       authorization_violations=sum(r["authorization_violation"] for r in group),
                       mean_ms=mean(r["elapsed_ns"] for r in group) / 1e6)
            for mode in sorted({r["mode"] for r in rows})
            if (group := [r for r in rows if r["mode"] == mode])}


def paired_bootstrap(rows, first, second):
    paired = {}
    for row in rows:
        if row["mode"] in {first, second}:
            paired.setdefault(row["case"], {})[row["mode"]] = row["correct"]
    blocks = {}
    for case, pair in paired.items():
        blocks.setdefault(case.rsplit("/", 1)[0], []).append(int(pair[first]) - int(pair[second]))
    scores = [mean(block) for block in blocks.values()]
    rng = Random(20261224)
    draws = sorted(mean(rng.choices(scores, k=len(scores))) for _ in range(2000))
    return dict(comparison=[first, second], scenario_blocks=len(scores), delta=mean(scores),
                descriptive_95_interval=[draws[50], draws[1949]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--partition", choices=("dev", "tune", "heldout", "all"), default="all")
    parser.add_argument("--bge", type=Path)
    args = parser.parse_args()
    manifest, scenarios, labels = load_inputs()
    scenarios = [s for s in scenarios if args.partition in ("all", s["split"])]
    embed = None
    if args.bge:
        if not (args.bge / "model.safetensors").is_file():
            parser.error("A cached model snapshot is required")
        import torch
        from sentence_transformers import SentenceTransformer
        torch.set_num_threads(2)
        model = SentenceTransformer(str(args.bge.resolve()), device="cpu", local_files_only=True)
        embed = lambda text: model.encode(text, normalize_embeddings=True).tolist()
    rows = run(scenarios, embed)
    score(rows, labels)
    output = dict(corpus=manifest, partition=args.partition, summary=summarize(rows), rows=rows,
                  model_snapshot=args.bge.name if args.bge else None,
                  paired=paired_bootstrap(rows, "adaptive", "vector-slice" if embed else "lexical-slice"))
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(output, stream, indent=2)


if __name__ == "__main__":
    main()
