"""Test helper: one worker PROCESS racing other processes to dispatch the same release.

    python release_claim_probe.py <ledger.db> <release_id> <go-file> <ready-file>

Signals readiness by creating <ready-file>, waits for <go-file>, then calls ReleaseStore.dispatch with a
slow send (so other workers arrive while the release is 'dispatching') and prints one JSON line:
{"outcome": "dispatched" | "already_dispatched" | "refused:<reason>", "sent": [payloads sent]}.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tide.release import ReleaseRefused, ReleaseStore  # noqa: E402
from tide.store import Ledger  # noqa: E402

database, release_id, go, ready = sys.argv[1:5]
ledger = Ledger(database)
store = ReleaseStore(ledger)
Path(ready).touch()
deadline = time.monotonic() + 60
while not Path(go).exists():
    if time.monotonic() > deadline:
        raise SystemExit("no start signal")
    time.sleep(0.002)
sent = []


def send(_, payload):
    time.sleep(0.3)
    sent.append(payload.decode("utf-8"))


try:
    outcome = store.dispatch(release_id, send, authority_check=lambda: True)
except ReleaseRefused as refused:
    outcome = f"refused:{refused.reason}"
ledger.close()
print(json.dumps({"outcome": outcome, "sent": sent}))
