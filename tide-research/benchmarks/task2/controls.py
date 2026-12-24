"""Supplementary negative cases and native A2 event cost. No installation."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.task2.scale import timed
from benchmarks.task2.fixtures import issue,pdf_bytes
from benchmarks.conversation.evaluate_v2 import AUTH
from document_extraction import DocumentStore
from intelligence.native_turn import native_turn
from intelligence.knowledge import Kind
from intelligence.physical_evidence import calculate,compare
from test_maintenance_a2 import World, draft, P, CountOpenHighPriorityQuery


def a2(count):
    with TemporaryDirectory() as d:
        w=World(Path(d)/"ledger")
        try:
            def apply():
                for i in range(count):
                    assert w.upsert(draft(i,1,P)).status=="applied"
            _,initial=timed(apply)
            query=CountOpenHighPriorityQuery(P)
            before,fresh=timed(lambda:w.evaluate(query)[0]["visible_count"])
            _,change=timed(lambda:w.delete("issue-0"))
            after,recompute=timed(lambda:w.evaluate(query)[0]["visible_count"])
            assert (before,after)==(count,count-1)
            return dict(n=count,initial=initial,fresh=fresh,withdrawal=change,
                        recompute=recompute,before=before,after=after)
        finally:
            w.ledger.close()


def cases():
    store=DocumentStore(":memory:")
    results=[]
    try:
        data=pdf_bytes()
        p=issue(store,AUTH,{"book":data})
        snap=p.acquire(AUTH.principal)
        cell=next(i for i in p.items if i.kind==Kind.CELL)
        def withheld(label,f):
            try:
                f()
            except (PermissionError,ValueError,KeyError) as e:
                results.append((label,type(e).__name__))
            else:
                raise AssertionError(label)
        p.items=tuple(replace(i,payload="{}") if i==cell else i for i in p.items)
        withheld("changed-content",lambda:p.acquire(AUTH.principal))
        p.items=snap.items
        obs=p.issued
        p.authority=lambda _:replace(obs,resources=obs.resources-{cell.source})
        withheld("revoked-cell",lambda:native_turn(snap,"Sum cost in book page 1 table 1"))
        p.authority=lambda _:obs
        p.items=tuple(i for i in p.items if i!=cell)
        withheld("missing-cell",lambda:p.acquire(AUTH.principal))
        for name,rows in (
            ("duplicate",[["Cost","Cost"],["10","20"]]),
            ("repeated",[["Cost","Team"],["10","A"],["Cost","Team"],["20","B"]]),
            ("mixed",[["Cost","Team"],["1 USD","A"],["2 EUR","B"]]),
            ("empty",[["Cost","Team"],["","A"],["2 EUR","B"]]),
            ("illegible",[["Cost","Team"],["?","A"],["2 EUR","B"]]),
            ("zero",[["Cost","Team"],["0","A"],["2","B"]])):
            other=issue(store,AUTH,{name:pdf_bytes(rows=rows)})
            op="percentage change" if name=="zero" else "sum"
            withheld(name,lambda:calculate(other.acquire(AUTH.principal),op,name,1,0,"cost"))
        multi=issue(store,AUTH,{"one":pdf_bytes(),"two":pdf_bytes(rows=[["Cost","Team"],["1 EUR","A"]])})
        withheld("different-units",lambda:compare(multi.acquire(AUTH.principal),
                                                  ("one",1,0,"cost"),("two",1,0,"cost")))
        book=issue(store,AUTH,{"book":pdf_bytes()})
        issued=book.acquire(AUTH.principal)
        issue(store,AUTH,{"book":pdf_bytes("both")})
        withheld("replacement",issued.check)
    finally:
        store.close()
    return results


if __name__=="__main__":
    output=dict(native_a2=[a2(n) for n in (16,64,160)],withheld=cases())
    with Path(__file__).with_name("controls-results.json").open("x") as stream:
        json.dump(output,stream,indent=2)
