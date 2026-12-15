"""Test transport only. Run with -I: Alen's oracle REFERENCE draft compiler (D3), never production A1.

Reads AT01 packets on stdin and writes {packet id: CompiledEvidence.to_dict()} on stdout.
"""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2] / "tide-oracle"
sys.path[:0] = [str(root)]
from tide_oracle.compiler import compile_packets
from tide_oracle.schema import parse_packet

compiled = compile_packets(tuple(parse_packet(document) for document in json.load(sys.stdin)))
assert not any(name.split(".")[0] in {"tide", "at01_harness", "issue_examples"} for name in sys.modules)
json.dump({key: value.to_dict() for key, value in compiled.items()}, sys.stdout)
