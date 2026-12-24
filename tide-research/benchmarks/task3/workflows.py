"""Small authored workflow probes. No external accounts."""
from dataclasses import replace
from intelligence.eligible_snapshot import Observation, FixtureProvider, manifest
from intelligence.entity_conversation import Record
from intelligence.knowledge import Item

CASES = (
    ("Impact: Relay",("Console","Dispatch guide"),3),
    ("Detailed research: Relay",("Console","Dispatch guide"),3),
    ("Incident: Delay",("Queue stalled","Update","resolved"),3),
    ("Progress: Launch",("blocked","reported"),3),
    ("Impact: Absent",(),0),
    ("Incident: Relay",(),0),
)


def catalog(auth):
    def row(loc,kind,title,text,**metadata):
        r=Record(loc,loc,"projection","fixture","org/example",kind,title,text,metadata)
        return Item.capture(r,auth,"publication","generation")
    return (row("a","commit","Relay","Routes jobs.",author="Dana",committer="Kay"),
            row("b","commit","Console","Client",depends_on=["a"]),
            row("c","document","Relay manual","Dispatch guide"),
            row("d","incident","Delay","Queue stalled",links=["e","g"]),
            row("e","commit","Update","Change",observed_at="2026-01-02T00:00:00Z"),
            row("f","project","Launch","Release",links=["e","h"]),
            row("g","issue","Repair","Fix",status="resolved",observed_at="2026-01-03T00:00:00Z"),
            row("h","milestone","Rollout","Waiting",status="blocked",observed_at="2026-01-01T00:00:00Z"))


def provider(auth,items=None):
    items=catalog(auth) if items is None else items
    resources=frozenset(i.source for i in items)
    obs=Observation(auth,"publication","generation",1000,True,resources,tuple((s,()) for s in resources),
                    frozenset(i.locator for i in items),"projection",item_digests=manifest(items))
    return FixtureProvider(obs,items,lambda p:obs if p==auth.principal else None,lambda:100,lambda:True)
