"""Controlled B0 fixture exercise. Requires the existing tests on PYTHONPATH."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from at01_harness import checkpoints
from test_durable_fresh import setup, apply, acknowledge, claim_fresh
from test_guarded_release import pin
from intelligence.temporal_execution import historical, FixturePartition
from tide.model import SourceReference
from tide.evaluator import evaluate
from tide.security import seal

PREFIX = {"service_owners":"Who owned service ", "open_high_priority":"List open high priority issues for ",
          "count_open_high_priority":"Count open high priority issues for ","issue_resolvers":"Who resolved issue "}


def question(request):
    payload = request.query.to_payload()
    target, = payload["params"].values()
    when = request.point.valid_at.isoformat().replace("+00:00","Z")
    return f"{PREFIX[payload['template']]}{target} as of {when} at epoch {request.point.known_epoch}"


def example(template, *, checkpoint=None, incomplete=False, wrong_source=False, revoked=False):
    with TemporaryDirectory() as directory:
        store,recipient,request,catalog,acl,snapshot = setup(Path(directory),template,incomplete=incomplete)
        try:
            if checkpoint is not None:
                packet = checkpoints()[checkpoint].input()
                from at01_harness import _point
                request = replace(request,point=_point(packet))
                # Test publisher explicitly certifies both revisions of registry A.
                # No implied authority over registry B.
                sources = frozenset(SourceReference(**r["source"]) for r in packet["facts"]
                                    if r["source"]["source_id"]=="synthetic:registry-a")
                cert, = acl.certificates
                cert = replace(cert,versions=tuple(sorted((s.source_id,s.version,s.resource_id) for s in sources)))
                acl = replace(acl,certificates=(cert,))
                apply(store,acl,"fixture-revisions")
                catalog = replace(catalog,source_bindings=frozenset((s,cert.key) for s in sources))
            auth = pin(store,recipient).context
            partition = FixturePartition(store.ledger.lineage_id,store.ledger.head(),auth,request.query,catalog)
            if wrong_source:
                catalog = replace(catalog,source_bindings=frozenset({(SourceReference("other","1","other"),catalog.scopes[0])}))
            if checkpoint is None and not (incomplete or wrong_source or revoked):
                expected = seal(evaluate(request.query,snapshot,auth,acl.policy.allows,requested_point=request.point,
                                         requested_snapshot_id=snapshot.snapshot_id,requested_mapping=request.mapping))
            admitted = lambda p:p==recipient
            start = perf_counter_ns()
            op = historical(question(request),auth,request.mapping)
            pending = op.prepare(store,recipient,catalog,admitted,partition=partition)
            response = None
            if pending.release_id:
                if revoked:
                    apply(store,replace(acl,certificates=()),"withdraw")
                delivery = claim_fresh(store,recipient,pending.release_id,admitted=admitted)
                if delivery:
                    response = json.loads(delivery.payload)
                    if checkpoint is None and not (incomplete or wrong_source or revoked):
                        assert delivery.payload==expected
                    acknowledge(store,recipient,delivery)
            ms = (perf_counter_ns()-start)/1e6
            if checkpoint is not None and not wrong_source:
                expected_rows = checkpoints()[checkpoint].expected["rows"]
                assert response is not None and [r["owner_id"] for r in response["rows"]]==[r["owner_id"] for r in expected_rows]
            elif incomplete or wrong_source or revoked:
                assert response is None
            else:
                assert response is not None
            return dict(template=template,question=question(request),ms=ms,status=pending.status.value,
                        recipient=[recipient.tenant,recipient.principal_id],policy_epoch=auth.policy_epoch,
                        released=response is not None,rows=response["rows"] if response else None)
        finally:
            store.ledger.close()


def run():
    basic = [example(t) for t in PREFIX]
    timeline = [example("service_owners",checkpoint=i) for i in range(4)]
    controls = [example("service_owners",**{key:True}) for key in ("incomplete","wrong_source","revoked")]
    controls.append(example("service_owners",checkpoint=0,wrong_source=True))
    # Same source A versions, naive latest-record lookup ignores VT and TT.
    facts = [r for r in checkpoints()[1].input()["facts"] if r["source"]["source_id"]=="synthetic:registry-a"]
    latest = max(facts,key=lambda f:(f["tx_from"],f["valid_from"]))["fields"]["owner_id"]
    return dict(basic=basic,timeline=timeline,controls=controls,latest=latest,
                latest_correct=sum([r["owner_id"] for r in case["rows"]]==[latest] for case in timeline))
