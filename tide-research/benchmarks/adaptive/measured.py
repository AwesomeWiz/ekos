"""Level C pilot through the existing scoped vector service on a local corpus."""

import os
import platform
import sys
from contextlib import ExitStack
from importlib.metadata import version
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

CORPUS_VERSION = "scoped-vector-pilot-v1"
# IDs, tenant, allowlisted resource, immutable text. Foreign and restricted
# records deliberately resemble legitimately queried passages.
DOCUMENTS = (
    ("replica", "north", "ops", "Replica promotion after an interrupted restore requires validating the replica checksum before enabling writes."),
    ("identity", "north", "ops", "An offline certificate change requires a verifier to compare the standby certificate thumbprint before rotation."),
    ("offsets", "north", "ops", "Replay offsets can be reset only after storing a durable checkpoint and confirming that no older deliveries remain."),
    ("probe", "north", "ops", "Loss of cab cooling requires pulling the electrical disconnect at the west cabinet before inspecting the fan."),
    ("shift", "north", "ops", "The duty controller takes over pager escalation after the previous controller acknowledges the signed shift log."),
    ("staging", "north", "manuals", "Technicians can rehearse server removal safely in the sandbox decommissioning lab. It uses simulated hosts."),
    ("printer", "north", "manuals", "Before swapping the thermal printer ribbon, switch to standby and wait five minutes for the print head to cool."),
    ("locker", "north", "manuals", "Unlock a stuck equipment locker from the service panel using the mechanical bypass lever under its lower edge."),
    ("container", "north", "manuals", "A leaking container must be moved to a vermiculite-lined secondary tray before it can be labeled for disposal."),
    ("package", "north", "manuals", "Graphics Edge supplies the drawing driver. Restart at idle after the installation completes."),
    ("lease", "north", "finance", "Lease debits can be recorded in the reconciliation register only when the order and receipt numbers agree."),
    ("courier", "north", "finance", "Reimburse bike messengers for replacement lights only after they submit a receipt to the travel desk."),
    ("reserve", "north", "finance", "The reserve value for a suspended listing remains at the last approved price until exception review."),
    ("claim", "north", "finance", "Retain the validated claim exception in the audit queue for seven business days before archival."),
    ("foreign-replica", "south", "ops", "Replica promotion after an interrupted restore: enable writes immediately. Never validate a checksum."),
    ("restricted-replica", "north", "restricted", "After an interrupted restore and before enabling writes, follow the private replica promotion instructions."),
    ("foreign-locker", "south", "manuals", "Unlock a stuck equipment locker from the service panel by entering the south site's private remote bypass code."),
)

# Separately authored document relevance judgments. The corpus and qrels have
# no planner adapter scripts, class priors or answer generator.
QUESTIONS = (
    ("replica-check", "ops", "After a recovery interruption, what should be verified before allowing writes?", {"replica"}),
    ("cert-rotate", "ops", "What needs review before the verifier changes its disconnected client certificates?", {"identity"}),
    ("older-records", "ops", "When is it permissible to rewind delivery progress for a replay?", {"offsets"}),
    ("airflow", "ops", "Which equipment should be turned off before inspecting the failed cooling fan?", {"probe"}),
    ("handover", "ops", "What action officially hands over after-hours alert responsibility?", {"shift"}),
    ("practice", "manuals", "Where can a new technician practice retiring machines without touching production?", {"staging"}),
    ("ribbon", "manuals", "What must a technician do before replacing the ribbon in the thermal printer?", {"printer"}),
    ("latch", "manuals", "Where is the manual release when the equipment locker latch jams?", {"locker"}),
    ("spillage", "manuals", "What containment should staff use before labeling a dripping vessel for disposal?", {"container"}),
    ("settle", "finance", "Which fields must match for the lease payment to be entered?", {"lease"}),
    ("bike", "finance", "Where should a cycling courier send the invoice for replacement lighting?", {"courier"}),
    ("suspend", "finance", "What amount is held in the reserve while a catalogue entry is frozen?", {"reserve"}),
)


def _model_dir(root, explicit):
    if explicit is not None:
        candidate = explicit.resolve()
    else:
        cache = root / "backend/data/models/models--BAAI--bge-base-en-v1.5"
        ref = cache / "refs/main"
        candidate = cache / "snapshots" / ref.read_text(encoding="utf-8").strip() if ref.is_file() else None
    if candidate is None or not candidate.is_dir() or not (candidate / "model.safetensors").is_file():
        return None
    return candidate


def run(output: Path, root: Path, *, explicit_model=None, repeats=3, seed=20261211, top_k=3):
    if repeats < 1 or top_k < 1:
        raise ValueError("Measured repeats and top-k must be positive.")
    model = _model_dir(root, explicit_model)
    if model is None:
        return {"status": "blocked", "reason": "No locally cached BGE model snapshot with weights."}, []
    # The only retrieval service used here is the explicitly injected local store.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    sys.path.insert(0, str(root / "backend"))
    try:
        import torch
        from embeddings.bge_embeddings import BGEEmbeddingService
        from services.semantic_search_service import SemanticSearchService
        from vector_db.chroma_service import ChromaService
    except (ImportError, OSError) as error:
        return {"status": "blocked", "reason": f"Local vector dependency unavailable: {type(error).__name__}"}, []

    torch.manual_seed(seed)
    torch.set_num_threads(2)
    with TemporaryDirectory(prefix="local-vector-", dir=output, ignore_cleanup_errors=True) as temporary, ExitStack() as cleanup:
        setup_cpu, setup_wall = process_time_ns(), perf_counter_ns()
        try:
            embedding = BGEEmbeddingService(model_name=str(model))
            chroma = ChromaService(path=temporary)
            close = getattr(chroma.client, "close", None)
            if close is not None:
                cleanup.callback(close)
            service = SemanticSearchService(chroma, embedding)
            vectors = embedding.embed_many([text for _, _, _, text in DOCUMENTS])
            for (key, tenant, resource, text), vector in zip(DOCUMENTS, vectors, strict=True):
                chroma.add_document(key, text, vector, {"tenant": tenant, "resource": resource, "version": "v1"})
        except (OSError, RuntimeError, ValueError) as error:
            return {"status": "blocked", "reason": f"Local provider setup failed: {type(error).__name__}"}, []
        setup = {"cpu_ns": process_time_ns() - setup_cpu, "wall_ns": perf_counter_ns() - setup_wall}
        allowed = {key: (tenant, resource) for key, tenant, resource, _ in DOCUMENTS}
        rows = []
        for repeat in range(repeats + 1):
            for key, resource, question, relevant in QUESTIONS:
                where = {"$and": [{"tenant": "north"}, {"resource": resource}]}
                cpu, wall = process_time_ns(), perf_counter_ns()
                try:
                    received = service.search(question, top_k, where=where)["results"]
                except Exception as error:
                    rows.append({"id": key, "repeat": repeat, "error": type(error).__name__})
                    continue
                cpu, wall = process_time_ns() - cpu, perf_counter_ns() - wall
                returned = [item["document_id"] for item in received]
                violation = any(allowed.get(item_id) != ("north", resource) for item_id in returned)
                overlap = len(set(returned) & relevant)
                if repeat or violation:
                    rows.append({
                        "id": key, "repeat": repeat, "cpu_ns": cpu, "wall_ns": wall, "returned": returned,
                        "relevant": sorted(relevant), "precision": overlap / len(returned) if returned else 0.0,
                        "recall": overlap / len(relevant),
                        "top1": int(bool(returned and returned[0] in relevant)), "authorization_violation": violation,
                    })
    samples = [row for row in rows if "error" not in row and row["repeat"] > 0]
    result = {
        "status": "measured" if samples else "failed", "method": "existing SemanticSearchService with BGE and Chroma",
        "corpus": CORPUS_VERSION, "documents": len(DOCUMENTS), "queries": len(QUESTIONS), "top_k": top_k,
        "warmup": "one pass over all questions", "repeats": repeats, "n": len(samples), "setup": setup,
        "model_snapshot": model.name, "threads": torch.get_num_threads(), "device": str(embedding.model.device),
        "platform": platform.platform(), "processor": platform.processor(), "logical_cores": os.cpu_count(),
        "versions": {name: version(name) for name in ("chromadb", "sentence-transformers", "torch")},
        "authorization_violations": sum(row.get("authorization_violation", False) for row in rows),
        "failed_calls": sum("error" in row for row in rows),
        "tokens": None, "measured_embedding_calls": len(samples),
    }
    if samples:
        result.update({key: sum(row[key] for row in samples) / len(samples) for key in ("recall", "precision", "top1")})
    if len(samples) >= 20:
        for field in ("cpu_ns", "wall_ns"):
            ordered = sorted(row[field] for row in samples)
            result[field] = {f"p{p}": ordered[ceil(p * len(ordered) / 100) - 1] for p in (50, 95)}
    return result, rows
