"""List and classify every E3 targeted-guard miss of cross_check_oracle.py (the report keeps only two).

    python bench/classify_e3_misses.py [--seeds 20] [--steps 80]

Replays the same seeds as cross_check_oracle.py (same workload, same oracle, same guard generator) for
the lane "A2 + oracle, targeted guards". For each miss it reports whether fresh B0 still equals the
cached answer (so under P-14 interpretation A nothing needed invalidating) and whether the state holds a
P-14 counterclaim (an issue with open effective rows in the query's project and in another project).
"""

import argparse
import json
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cross_check_oracle as bench  # noqa: E402
from test_maintenance_a2 import World  # noqa: E402


def counterclaim(world, project):
    projects = {}
    for row in bench.export_rows(world):
        if row["tx_to"] is None and row["time_basis"] == "effective":
            fields = json.loads(row["fields"])
            projects.setdefault(fields["issue_id"], set()).add(fields["project_id"])
    return any(project in ps and len(ps - {None}) > 1 for ps in projects.values())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--steps", type=int, default=80)
    args = parser.parse_args()
    misses = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        for seed in range(args.seeds):
            rng = random.Random(seed)
            world = bench.OracleWorld(Path(directory) / f"{seed}.db", guards=bench.targeted_guards)
            for k in range(args.steps):
                bench.step(world, rng, 10_000 + k, Counter())
                for key, query in bench.KEYS:
                    record = world.m.reusable(bench.T, key)
                    if record is None:
                        world.compile(key, query)
                        continue
                    fresh = world.evaluate(query)[0]
                    if record.result != fresh:
                        misses.append({"seed": seed, "step": k, "key": key, "cached": record.result["status"],
                                       "oracle_fresh": fresh["status"],
                                       "b0_fresh_equals_cached": World.evaluate(world, query)[0] == record.result,
                                       "p14_counterclaim": counterclaim(world, query.project_id)})
                        world.compile(key, query)
            world.ledger.close()
    print(json.dumps({"config": {"seeds": args.seeds, "steps": args.steps, **bench.provenance()},
                      "misses": misses}, indent=1))


if __name__ == "__main__":
    main()
