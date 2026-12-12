"""Operations CLI:  python -m tide.cli <command> ...

  init     <ledger.db>                      create/migrate a ledger
  verify   <ledger.db>                      offline invariant check (exit 1 on problems)
  backup   <ledger.db> <backup.db>          online, verified backup
  restore  <backup.db> <new-ledger.db>      verified restore with a new lineage
  project  <ledger.db> [--rebuild] [--once] drain the outbox into Neo4j

The projection reads NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD from the environment (the same names
as docker/docker-compose.yml) and needs the ``neo4j`` Python driver installed. Secrets are never
accepted as command-line arguments.
"""

import argparse
import json
import os
import sys
import time

from .maintenance import Maintenance
from .ops import backup, restore, verify
from .projection import Neo4jGraphSink, ProjectionWorker
from .store import Ledger


def _neo4j_driver():
    try:
        from neo4j import GraphDatabase  # optional dependency, imported only here
    except ImportError as error:
        raise SystemExit("The 'neo4j' driver is not installed (pip install neo4j).") from error
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    user, password = os.environ.get("NEO4J_USERNAME"), os.environ.get("NEO4J_PASSWORD")
    if not user or not password:
        raise SystemExit("Set NEO4J_USERNAME and NEO4J_PASSWORD in the environment.")
    return GraphDatabase.driver(uri, auth=(user, password))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tide")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init").add_argument("ledger")
    sub.add_parser("verify").add_argument("ledger")
    b = sub.add_parser("backup")
    b.add_argument("ledger")
    b.add_argument("destination")
    r = sub.add_parser("restore")
    r.add_argument("backup")
    r.add_argument("destination")
    p = sub.add_parser("project")
    p.add_argument("ledger")
    p.add_argument("--rebuild", action="store_true")
    p.add_argument("--once", action="store_true")
    p.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args(argv)

    if args.command == "init":
        ledger = Ledger(args.ledger)
        print(json.dumps({"lineage_id": ledger.lineage_id, "head": ledger.head()}))
        return 0
    if args.command == "verify":
        report = verify(args.ledger)
        print(json.dumps({"ok": report.ok, "problems": report.problems, "counts": report.counts}, indent=2))
        return 0 if report.ok else 1
    if args.command == "backup":
        report = backup(Ledger(args.ledger), args.destination)
        print(json.dumps({"ok": report.ok, "counts": report.counts, "digest": report.digest}))
        return 0
    if args.command == "restore":
        lineage, report = restore(args.backup, args.destination)
        print(json.dumps({"lineage_id": lineage, "ok": report.ok, "counts": report.counts}))
        return 0
    if args.command == "project":
        ledger = Ledger(args.ledger)
        driver = _neo4j_driver()
        try:
            sink = Neo4jGraphSink(driver)
            sink.ensure_schema()
            worker = ProjectionWorker(Maintenance(ledger), sink)
            if args.rebuild:
                print(json.dumps({"rebuilt_versions": worker.rebuild(ledger)}))
            while True:
                applied = worker.drain()
                if worker.degraded:
                    print(json.dumps({"degraded": True, "action": "run with --rebuild"}), file=sys.stderr)
                    return 2
                if args.once:
                    print(json.dumps({"applied": applied}))
                    return 0
                time.sleep(args.interval)
        finally:
            driver.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
