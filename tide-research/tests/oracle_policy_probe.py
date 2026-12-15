"""Test transport only. Run with -I, neutral inputs, and no research imports."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2] / "tide-oracle"
sys.path[:0] = [str(root), str(root / "tests")]
from builders_v2 import run_v2
from tide_oracle.policy_v2 import AuthorityPin, AuthorityMismatch


def judge(case):
    try:
        return run_v2(case["packet"], rules=case["rules"], memberships=case["memberships"],
                      scopes=case["scopes"], lineage=case["lineage"],
                      expired=lambda _: case["expired"], pin=AuthorityPin(**case["pin"]))["result"]
    except AuthorityMismatch:
        return {"status": "authority_mismatch"}


answers = [judge(case) for case in json.load(sys.stdin)]
assert not any(name.split(".")[0] in {"tide", "at01_harness", "issue_examples"} for name in sys.modules)
json.dump(answers, sys.stdout)
