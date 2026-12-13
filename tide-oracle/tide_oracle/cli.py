"""Process entry for the AT01 oracle lane.

Contract (AT01 harness ``compare_oracle``): stdin is a UTF-8 JSON array of packet
v1 objects; stdout must be one JSON object mapping every checkpoint id to
``{"result": ..., "context": ...}``; exit status 0 on success.

Options:
  --validate-only   parse the packets and print a summary instead of results
  --trace=PATH      also write internal judgement traces (reason codes, hidden
                    candidate counts, authorized counterevidence) to PATH as JSON.
                    Traces never go to stdout.
  --evidence=PATH   also compile evidence for every checkpoint and write
                    ``{id: {status, evidence_completeness, reason, bundle}}`` to
                    PATH as JSON. Bundles contain internal authorization data;
                    they never go to stdout.

Exit codes used by this oracle:
  0  success
  2  input violates the packet contract (message on stderr, no data echoed)
"""

import json
import sys
from collections import Counter
from pathlib import Path

from .compiler import compile_packets
from .errors import OracleInputError
from .evaluate import evaluate_packets
from .judgment import Abstain
from .schema import parse_packets

EXIT_OK = 0
EXIT_INPUT = 2


def _read_stdin() -> object:
    # Decode explicitly: under `python -I` on Windows the text stdin encoding is the locale's.
    return json.loads(sys.stdin.buffer.read().decode("utf-8"))


def _write_stdout(document: object) -> None:
    sys.stdout.buffer.write(json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii"))
    sys.stdout.buffer.write(b"\n")
    sys.stdout.buffer.flush()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    validate_only = "--validate-only" in args
    paths = {option: [arg.partition("=")[2] for arg in args if arg.startswith(f"{option}=")]
             for option in ("--trace", "--evidence")}
    unknown = [arg for arg in args
               if arg != "--validate-only" and not any(arg.startswith(f"{option}=") for option in paths)]
    unknown += [option for option, values in paths.items() if len(values) > 1 or (values and not values[0])]
    traces, evidence = paths["--trace"], paths["--evidence"]
    if unknown:
        print(f"tide-oracle: unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return EXIT_INPUT
    try:
        packets = parse_packets(_read_stdin())
    except json.JSONDecodeError as error:
        print(f"tide-oracle: stdin is not valid JSON (line {error.lineno}, column {error.colno})", file=sys.stderr)
        return EXIT_INPUT
    except UnicodeDecodeError:
        print("tide-oracle: stdin is not valid UTF-8", file=sys.stderr)
        return EXIT_INPUT
    except OracleInputError as error:
        print(f"tide-oracle: invalid packet input: {error}", file=sys.stderr)
        return EXIT_INPUT

    if validate_only:
        _write_stdout({
            "packets": len(packets),
            "templates": dict(sorted(Counter(packet.query.template for packet in packets).items())),
        })
        return EXIT_OK

    judgments = evaluate_packets(packets)
    if traces:
        Path(traces[0]).write_text(json.dumps({
            checkpoint_id: {
                "status": judgment.wire()["result"]["status"],
                "reason": judgment.outcome.reason if isinstance(judgment.outcome, Abstain) else None,
                "trace": [list(item) for item in judgment.trace],
            } for checkpoint_id, judgment in judgments.items()
        }, sort_keys=True, indent=1, default=list), encoding="utf-8")
    if evidence:
        compiled = compile_packets(packets)
        Path(evidence[0]).write_text(json.dumps(
            {checkpoint_id: item.to_dict() for checkpoint_id, item in compiled.items()},
            sort_keys=True, indent=1), encoding="utf-8")
    _write_stdout({checkpoint_id: judgment.wire() for checkpoint_id, judgment in judgments.items()})
    return EXIT_OK
