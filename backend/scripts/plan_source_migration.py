"""Dry-run reconstruction from an operator-supplied metadata-only inventory."""

import argparse
import json
from pathlib import Path
from knowledge.source_migration import plan_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    print(json.dumps(plan_file(args.inventory), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
