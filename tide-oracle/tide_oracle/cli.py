"""Process entry for the AT01 oracle lane.

Contract (AT01 harness ``compare_oracle``): stdin is a UTF-8 JSON array of packet
v1 objects; stdout must be one JSON object mapping every checkpoint id to
``{"result": ..., "context": ...}``; exit status 0 on success.

Exit codes used by this oracle:
  0  success
  2  input violates the packet contract (message on stderr, no data echoed)
  3  requested evaluation is not implemented yet
"""

import json
import sys
from collections import Counter

from .errors import OracleInputError
from .schema import parse_packets

EXIT_OK = 0
EXIT_INPUT = 2
EXIT_NOT_IMPLEMENTED = 3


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
    unknown = [arg for arg in args if arg != "--validate-only"]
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

    print("tide-oracle: template evaluation is not implemented yet; use --validate-only", file=sys.stderr)
    return EXIT_NOT_IMPLEMENTED
