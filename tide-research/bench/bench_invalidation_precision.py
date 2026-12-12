"""Invalidation soundness and precision: T0 (guards + witnesses) against B2-like and B4-like baselines.

For every event of a seeded synthetic issue workload over certified scopes:

* ground truth: a cached entry CHANGED if its stored result differs from a fresh B0 evaluation;
* T0      = what A2 actually marked DIRTY (record dependencies + predicate guards);
* B2-like = record-only: entries whose witnessed versions the event closed (unsound by design);
* B4-like = relation-wide: every entry over the ``issue`` relation;
* false negatives = changed but not invalidated (soundness; must be 0 for T0 and B4);
* precision       = changed / invalidated (higher means less wasted recomputation).

Policy, mapping and coverage transitions are excluded: they invalidate by generation stamp, not by guard.

Usage:  python bench/bench_invalidation_precision.py [--seeds 5] [--steps 150] [--out results.json]
"""

import argparse
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from test_maintenance_a2 import KEYS, SCOPES, T, World, draft, witnessed  # noqa: E402
from tide.model import TimeBasis  # noqa: E402
from tide.store import LedgerIntegrityError  # noqa: E402


def run(directory: Path, seed: int, steps: int, observed_rate: float) -> dict:
    rng = random.Random(seed)
    w = World(directory / f"precision-{seed}.db")
    for key, query in KEYS:
        w.compile(key, query)
    totals = {name: {"invalidated": 0, "changed_hit": 0, "false_negatives": 0} for name in ("T0", "B2", "B4")}
    changed_total = events = 0
    version = 10_000
    for _ in range(steps):
        version += 1
        n = rng.randint(1, 12)
        cached = {key: w.m.lookup(T, key) for key, _ in KEYS}
        deps = {key: set(witnessed(record.result)) for key, record in cached.items()}
        before = w.m.outbox_fetch("precision", 100_000)
        try:
            if rng.random() < 0.8 or not w.facts:
                project = rng.choice(list(SCOPES)[:3] + [None])
                basis = TimeBasis.OBSERVED if rng.random() < observed_rate else TimeBasis.EFFECTIVE
                w.upsert(draft(n, version, project, rng.choice("19"), rng.choice(["100", "300"]), basis))
            else:
                w.delete(rng.choice(sorted(w.facts)))
        except LedgerIntegrityError:
            continue
        events += 1
        new = [m for m in w.m.outbox_fetch("precision", 100_000) if m["seq"] > (before[-1]["seq"] if before else 0)]
        closed = {(d["fact_id"], v) for m in new if m["payload"].get("delta")
                  for d in [m["payload"]["delta"]] for v in d["closed"]}
        for message in new:
            w.m.outbox_ack("precision", message["seq"], message["epoch"])
        for key, query in KEYS:
            fresh = w.evaluate(query)[0]
            changed = cached[key].result != fresh
            changed_total += changed
            hits = {"T0": w.state(key) == "DIRTY",
                    "B2": any((ref.fact_id, ref.version) in closed for ref in deps[key]),
                    "B4": True}
            for name, hit in hits.items():
                totals[name]["invalidated"] += hit
                totals[name]["changed_hit"] += hit and changed
                totals[name]["false_negatives"] += changed and not hit
            if w.state(key) == "DIRTY" or changed:
                w.compile(key, query)
    for name, t in totals.items():
        t["precision"] = round(t["changed_hit"] / t["invalidated"], 3) if t["invalidated"] else None
    w.ledger.close()
    return {"seed": seed, "events": events, "entries": len(KEYS), "changed": changed_total, "algorithms": totals}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--steps", type=int, default=150)
    parser.add_argument("--observed-rate", type=float, default=0.05)
    parser.add_argument("--out")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        runs = [run(Path(directory), seed, args.steps, args.observed_rate) for seed in range(args.seeds)]
    summary = {name: {k: sum(r["algorithms"][name][k] for r in runs)
                      for k in ("invalidated", "changed_hit", "false_negatives")} for name in ("T0", "B2", "B4")}
    for name, s in summary.items():
        s["precision"] = round(s["changed_hit"] / s["invalidated"], 3) if s["invalidated"] else None
    result = {"config": vars(args), "summary": summary, "runs": runs}
    text = json.dumps(result, indent=2)
    print(json.dumps({"config": vars(args), "summary": summary}, indent=2))
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
