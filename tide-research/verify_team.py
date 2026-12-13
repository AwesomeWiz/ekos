"""Run strict AT01 and the isolated independent suite with all frozen inputs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "tide-research"
TESTS = RESEARCH / "tests"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Include the R2-R8 research suites")
    args = parser.parse_args()
    suites = ["tests"]
    if args.all:
        suites += ["integration-tests", "enterprise-tests", "agent-tests", "reasoning-tests",
                   "model-tests", "planner-tests", "benchmarks/adaptive/tests", "benchmarks/enterprise/tests",
                   "benchmarks/agents/tests", "benchmarks/evidence_support/tests"]
    common = [sys.executable, "-m", "pytest", "-q", "-rs", "--strict-config", "--strict-markers",
              "-p", "no:cacheprovider", "--tb=short"]
    with TemporaryDirectory() as directory:
        packets = Path(directory) / "packets.json"
        env = dict(os.environ, TIDE_AT01_STRICT="1", TIDE_AT01_STORE="at01_store_adapter:real_store",
                   TIDE_AT01_POLICY="at01_policy_adapter:acquire",
                   TIDE_AT01_ORACLE=str(ROOT / "tide-oracle/oracle_main.py"))
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(TESTS), env.get("PYTHONPATH"))))
        subprocess.run([*common, "--import-mode=importlib", *suites], cwd=RESEARCH, env=env, check=True)
        sys.path.insert(0, str(TESTS))
        from at01_harness import checkpoints
        neutral = [case.input() for case in checkpoints()]
        if len(neutral) != 94 or len({p["id"] for p in neutral}) != 94:
            raise ValueError("Frozen checkpoint set changed")
        packets.write_text(json.dumps(neutral), encoding="utf-8")
        # Do not put research code or adapters on the independent suite's path.
        independent = dict(os.environ, TIDE_RESEARCH_FIXTURES=str(TESTS / "fixtures"),
                           TIDE_AT01_PACKETS=str(packets))
        subprocess.run([*common, "tests"], cwd=ROOT / "tide-oracle", env=independent, check=True)


if __name__ == "__main__":
    main()
