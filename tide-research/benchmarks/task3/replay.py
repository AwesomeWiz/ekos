"""Run Task 2 in scratch and compare already-delivered recipient fixtures, no new dispatch."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from benchmarks.task2 import qualification as q, controls
from intelligence.temporal_execution import historical


def audit(history):
    # Inputs are trusted synthetic outputs produced inside this run only.
    points={}
    for case in history["timeline"]:
        if (not case["released"] or case["recipient"]!=history["timeline"][0]["recipient"]
                or case["policy_epoch"]!=history["timeline"][0]["policy_epoch"]):
            raise PermissionError
        auth=q.AuthorizationContext(q.Principal(*case["recipient"]),case["policy_epoch"])
        request=historical(case["question"],auth).request
        if request.query!=historical(history["timeline"][0]["question"],auth).request.query:
            raise ValueError
        point=request.point
        points.setdefault(point.valid_at.isoformat(),[]).append((point.known_epoch,case["rows"]))
    changes=[]
    for vt,events in points.items():
        events.sort(key=lambda e:e[0])
        for (before,old),(after,new) in zip(events,events[1:]):
            if before>=after:
                raise ValueError
            changes.append(dict(effective=vt,observed=[before,after],earlier=old,later=new,
                                owners_changed=[r["owner_id"] for r in old]!=[r["owner_id"] for r in new]))
    return changes


def stable(obj):
    if isinstance(obj,list):
        return [stable(x) for x in obj]
    if isinstance(obj,dict):
        return {k:stable(v) for k,v in obj.items() if not k.endswith(("_ms","_ns","_bytes")) and k!="ms"}
    return obj


if __name__=="__main__":
    original=q.ROOT
    with TemporaryDirectory() as scratch:
        q.ROOT=Path(scratch)
        q.main()
        got=json.loads((q.ROOT/"qualification-results.json").read_bytes())
        prior=json.loads((original/"qualification-results.json").read_bytes())
        matches={k:stable(got[k])==stable(v) for k,v in prior.items()}
        print(matches)
        checks=list(map(list,controls.cases()))
        assert checks==json.loads((original/"controls-results.json").read_bytes())["withheld"]
        data=dict(matches=matches,controls=checks,history=audit(got["temporal"]),regression=got["regression"])
        with Path(__file__).with_name("replay.json").open("x") as f:
            json.dump(data,f,indent=2)
