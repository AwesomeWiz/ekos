"""Cross-check A2 and B0 against Alen's independent oracle (opt-in; the oracle is never imported by tide).

    python bench/cross_check_oracle.py [--seeds 20] [--steps 80] [--out results.json]
    TIDE_ORACLE_PATH=<checkout>/tide-oracle python bench/cross_check_oracle.py ...   # another oracle

Random synthetic workloads run on the real ledger (upserts, project moves, counterclaims from a second
fact of the same issue, observed rows, deletes, gaps, late and unknown events, reconciliations, policy
changes). After every step, for each membership query (List and Count, two projects):

E1  B0 and the oracle evaluate the same committed ledger state (exported as an AT01 packet).
    Disagreements are counted and classified.
E2  A2 + B0: every READY entry returned by ``reusable`` must equal fresh B0, using the oracle's own
    guard generator: the full set, and the targeted set without the ``issue`` wildcard.
E3  A2 + oracle (P-14 interpretation B): the same check, with the oracle as the evaluator. Guard sets:
    targeted only; full; targeted plus witness-scoped ``issue_id`` guards for the scope's direct rows.
"""

import argparse
import json
import os
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Defaults to the oracle subtree integrated on phase-2-integration (tide-oracle/ at the repository root).
ORACLE = os.environ.get("TIDE_ORACLE_PATH") or str(ROOT.parent / "tide-oracle")
if not (Path(ORACLE) / "tide_oracle").is_dir():
    raise SystemExit("Set TIDE_ORACLE_PATH to a tide-oracle directory (Alen's independent oracle).")
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), ORACLE]

from oracle_packets import export_rows, packet  # noqa: E402
from test_maintenance_a2 import KEYS, P, SCOPES, T, World, draft  # noqa: E402
from tide.dependencies import LogicalGuard  # noqa: E402
from tide.model import TimeBasis  # noqa: E402
from tide.store import LedgerIntegrityError  # noqa: E402
from tide_oracle.evaluate import evaluate_packet  # noqa: E402
from tide_oracle.guards import conservative_guards, targeted  # noqa: E402
from tide_oracle.schema import bind_query as oracle_bind, parse_packet  # noqa: E402


def oracle_query(query):
    return oracle_bind(query.to_payload(), "query")


def convert(guards):
    return tuple(LogicalGuard(g.relation, g.key_kind, g.value) for g in guards)


def full_guards(query, snapshot):
    return convert(conservative_guards(oracle_query(query), T))


def targeted_guards(query, snapshot):
    return convert(targeted(conservative_guards(oracle_query(query), T)))


def oracle_result(world, query):
    document, snapshot, fence, rows = packet(world, query)
    return evaluate_packet(parse_packet(document)).wire()["result"], snapshot, fence


class OracleWorld(World):
    """Same ledger and A2; the cached results come from the oracle instead of B0."""

    def evaluate(self, query):
        return oracle_result(self, query)


def witness_scoped(query, snapshot, world=None):
    """Targeted guards plus issue_id guards for every issue with a direct row (project P or none)."""
    rows = export_rows(world)
    direct = {json.loads(r["fields"])["issue_id"] for r in rows
              if r["k2"] in (query.project_id, None) and r["tx_to"] is None}
    return targeted_guards(query, snapshot) + tuple(LogicalGuard("issue", "issue_id", i) for i in sorted(direct))


def step(world, rng, version, counter):
    n = rng.randint(1, 6)
    fact_id = f"issue-{n}" if rng.random() > 0.3 else f"issue-{n}-alt"   # alt facts create counterclaims
    roll = rng.random()
    try:
        if roll < 0.50:
            project = rng.choice([P, "jira:demo:project:200", None])
            basis = TimeBasis.OBSERVED if rng.random() < 0.08 else TimeBasis.EFFECTIVE
            gap = rng.random() < 0.05
            world.upsert(draft(n, version, project, rng.choice("19"), rng.choice(["100", "300"]), basis, fact=fact_id),
                         fact_id=fact_id, seq=(world.seq[SCOPES[project]] + 2) if gap else None)
        elif roll < 0.62 and world.facts:
            world.delete(rng.choice(sorted(world.facts)))
        elif roll < 0.66:
            scope = rng.choice(list(SCOPES.values()))
            if world.seq[scope] >= 1:
                world.send(f"issue-{n}", [], scope=scope, operation="delete", seq=1)
        elif roll < 0.69:
            world.send(fact_id, [], scope=rng.choice(list(SCOPES.values())), operation="unknown_change")
        elif roll < 0.85:
            scope = rng.choice(list(SCOPES.values()))
            snapshot = world.scope_snapshot(scope)
            if snapshot and rng.random() < 0.3:
                snapshot.pop(rng.choice(sorted(snapshot)))
            world.reconcile(scope, f"synthetic:rec:{version}", snapshot)
        else:
            pool = sorted({d.resource_id for d in world.facts.values()})
            world.set_denied(set(rng.sample(pool, k=min(len(pool), rng.randint(0, 2)))))
        counter["applied"] += 1
    except LedgerIntegrityError:
        counter["rejected"] += 1


def differential(directory, seed, steps, world_type, guards):
    """Returns (reuse checks, mismatches)."""
    rng = random.Random(seed)
    w = world_type(directory / f"{world_type.__name__}-{guards.__name__}-{seed}.db", guards=guards)
    if guards is witness_scoped:
        w.guards = lambda q, s: witness_scoped(q, s, w)
    checks, mismatches, counter = 0, [], Counter()
    for k in range(steps):
        step(w, rng, 10_000 + k, counter)
        for key, query in KEYS:
            record = w.m.reusable(T, key)
            if record is None:
                w.compile(key, query)
                continue
            checks += 1
            fresh = w.evaluate(query)[0]
            if record.result != fresh:
                mismatches.append({"seed": seed, "step": k, "key": key, "cached": record.result["status"],
                                   "fresh": fresh["status"]})
                w.compile(key, query)
    w.ledger.close()
    return checks, mismatches


def agreement(directory, seed, steps):
    rng = random.Random(seed)
    w = World(directory / f"agree-{seed}.db")
    pairs, samples, counter = Counter(), [], Counter()
    for k in range(steps):
        step(w, rng, 10_000 + k, counter)
        for key, query in KEYS:
            b0 = w.evaluate(query)[0]
            oracle = oracle_result(w, query)[0]
            if b0 == oracle:
                pairs["agree", b0["status"]] += 1
                continue
            rows = export_rows(w)
            open_rows = [json.loads(r["fields"]) for r in rows if r["tx_to"] is None and r["time_basis"] == "effective"]
            projects_by_issue = {}
            for f in open_rows:
                projects_by_issue.setdefault(f["issue_id"], set()).add(f["project_id"])
            counterclaim = any(query.project_id in ps and len(ps - {None}) > 1 for ps in projects_by_issue.values())
            label = "P-14 counterclaim" if counterclaim else "other"
            pairs[label, f"B0={b0['status']} oracle={oracle['status']}"] += 1
            if len(samples) < 3:
                samples.append({"seed": seed, "step": k, "key": key, "b0": b0, "oracle": oracle})
    w.ledger.close()
    return pairs, samples


def _git(directory, *args):
    import subprocess
    try:
        return subprocess.check_output(["git", "-C", str(directory), *args], text=True,
                                       stderr=subprocess.DEVNULL).strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def provenance():
    """Commits the run used: the tide code (and whether its tree had local changes) and the oracle."""
    return {"tide_commit": _git(ROOT, "rev-parse", "HEAD"),
            "tide_dirty": bool(_git(ROOT, "status", "--porcelain", "--", ".")),
            "oracle_commit": _git(ORACLE, "log", "-1", "--format=%H", "--", "."),
            "python": sys.version.split()[0]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--steps", type=int, default=80)
    parser.add_argument("--out")
    args = parser.parse_args()
    oracle = Path(ORACLE).resolve()
    shown = oracle.relative_to(ROOT.parent).as_posix() if oracle.is_relative_to(ROOT.parent) else "external"
    report = {"config": {"seeds": args.seeds, "steps": args.steps, "oracle": shown, **provenance()}}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        directory = Path(directory)
        pairs, samples = Counter(), []
        for seed in range(args.seeds):
            p, s = agreement(directory, seed, args.steps)
            pairs.update(p)
            samples += s
        report["E1_b0_vs_oracle"] = {"counts": {" | ".join(k): v for k, v in sorted(pairs.items())},
                                     "samples": samples[:3]}
        for name, world_type, guard_sets in (("E2_a2_with_b0", World, (full_guards, targeted_guards)),
                                             ("E3_a2_with_oracle", OracleWorld,
                                              (targeted_guards, full_guards, witness_scoped))):
            report[name] = {}
            for guards in guard_sets:
                checks, misses = 0, []
                for seed in range(args.seeds):
                    c, m = differential(directory, seed, args.steps, world_type, guards)
                    checks += c
                    misses += m
                report[name][guards.__name__] = {"reuse_checks": checks, "missed_invalidations": len(misses),
                                                 "first": misses[:2]}
    text = json.dumps(report, indent=2, default=str)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
