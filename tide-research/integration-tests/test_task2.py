from dataclasses import replace
import json
import pytest

from benchmarks.conversation.evaluate_v2 import AUTH
from benchmarks.task2.fixtures import issue, pdf_bytes
from intelligence.eligible_snapshot import EligibleIndex, require_chain
from intelligence.knowledge import Item, Kind, Proof
from intelligence.knowledge_plan import Target
from intelligence.entity_conversation import Record
from intelligence.incremental import MaintenanceTurn
from intelligence.native_turn import native_turn
from intelligence.physical_evidence import calculate, compare, structure
from intelligence.diagram_structure import Interpretation, interpret
from tide.model import Principal


@pytest.fixture
def store():
    pytest.importorskip("reportlab")
    db = pytest.importorskip("document_extraction").DocumentStore(":memory:")
    yield db
    db.close()


def test_index():
    def rows():
        for i in range(301):
            yield Record(str(i),str(i),"rev","source","org/repo","commit","job "+str(i),"",
                         {"aliases":["Bridge"] if i in (0,300) else []})
    target = Target("Bridge","commit","author")
    data = tuple(rows())
    with pytest.raises(PermissionError):
        EligibleIndex(data,lambda:False,301)
    with pytest.raises(PermissionError):
        EligibleIndex(data,lambda:True,302)
    live = [True]
    index = EligibleIndex(data,lambda:live[0],301)
    assert index.lookup(target)[0].state=="ambiguous"
    with pytest.raises(OverflowError):
        index.lookup(target,1)
    live[0]=False
    with pytest.raises(PermissionError):
        index.lookup(target)


@pytest.mark.parametrize("change",["expiry","withdrawal","publication","principal","tenant","incomplete","generation","deep"])
def test_scope(store,change):
    provider = issue(store,AUTH,{"book":pdf_bytes()})
    obs = provider.issued
    user = AUTH.principal
    if change=="expiry":
        provider.clock=lambda:1000
    elif change=="withdrawal":
        store.withdraw(__import__("document_extraction").DocumentRef(user.tenant,"fixture","book"))
    elif change=="principal":
        user=Principal(user.tenant,"another")
    elif change=="tenant":
        user=Principal("elsewhere",user.principal_id)
    elif change=="deep":
        cell=next(i for i in provider.items if i.kind==Kind.CELL)
        edges=dict(obs.lineage)
        table,=edges[cell.source]
        page,=edges[table]
        limited=replace(obs,resources=obs.resources-{page})
        with pytest.raises(PermissionError):
            require_chain(limited,(cell.source,))
        provider.issued=limited
        provider.authority=lambda _:limited
    else:
        new=replace(obs,**({"complete":False} if change=="incomplete" else {change:"replacement"}))
        provider.authority=lambda _:new
    with pytest.raises(PermissionError):
        provider.acquire(user)


def test_midturn_invalidation(store):
    provider=issue(store,AUTH,{"book":pdf_bytes()})
    snap=provider.acquire(AUTH.principal)
    clock=iter([200,300,1001])
    provider.clock=lambda:next(clock)
    with pytest.raises(PermissionError):
        native_turn(snap,"Sum cost in book page 1 table 1")


@pytest.mark.parametrize("row",["","unreadable","2 EUR","-1 USD","0 USD"])
def test_numerical(store,row):
    p=issue(store,AUTH,{"book":pdf_bytes(rows=[["Cost","Category"],["1.25 USD","A"],[row,"B"]])})
    snap=p.acquire(AUTH.principal)
    args = ("book",1,0,"cost")
    if row in ("-1 USD","0 USD"):
        assert calculate(snap,"sum",*args).display()==("0.25 USD" if row.startswith("-") else "1.25 USD")
    else:
        with pytest.raises(ValueError):
            calculate(snap,"sum",*args)
    assert calculate(snap,"sum",*args,where=("Category","A")).display()=="1.25 USD"


def test_composition(store):
    p=issue(store,AUTH,{"metrics":pdf_bytes(second=True),"other":pdf_bytes()})
    snap=p.acquire(AUTH.principal)
    assert compare(snap,("metrics",1,1,"cost"),("other",1,0,"Cost")).display()=="26.5 USD"
    response=native_turn(snap,"Connections in metrics page 2 + Read metrics page 1",p.geometry)
    assert "Relay → Queue" in response.text and "Café" in response.text
    assert len(response.locators)==5
    assert all("rows" not in json.loads(i.payload)["evidence"]["content"] for i in p.items if i.resource_type=="table")
    for item in p.items:
        assert Item.read(item.serialize())==item


@pytest.mark.parametrize("style",["repeat","crop","nested","rotated","curve","mixed"])
def test_uncertain(store,style):
    p=issue(store,AUTH,{"book":pdf_bytes(style)})
    with pytest.raises((ValueError,PermissionError)):
        native_turn(p.acquire(AUTH.principal),"Connections in book page 2",p.geometry)


def test_no_vision_promotion(store):
    p=issue(store,AUTH,{"book":pdf_bytes("crossing")})
    diagram = structure(p.acquire(AUTH.principal),p.geometry[0],2)
    assert len(diagram.connections)==2
    example=Interpretation("fake",diagram.connections[0],"candidate",True)
    check=lambda digest:digest=="fake"
    assert interpret(diagram,lambda _:example,"fake",check) is None
    assert interpret(diagram,lambda _:example,"fake",check,synthetic=True)==example
    forged=replace(example,connection=replace(example.connection,end="unknown"))
    assert interpret(diagram,lambda _:forged,"fake",check,synthetic=True) is None
    p.geometry[0].primitives.clear()
    with pytest.raises(PermissionError):
        structure(p.acquire(AUTH.principal),p.geometry[0],2)


def test_incremental():
    items={n:Item.capture(Record(n,n,"rev","source","repo","commit",n,"",{}),AUTH,"p","g") for n in "abc"}
    steps={"pair":Proof("count",(("a","b"),)),"claim":Proof("equivalent",(("pair",),("c",)))}
    calls=[]
    def operator(op,inputs):
        calls.append(op)
        return 2 if op=="count" or inputs[0]==items["c"] else inputs[0]
    turn=MaintenanceTurn(AUTH,steps,operator)
    denied=set()
    refresh=lambda:turn.refresh(items,lambda i:i.locator not in denied,lambda:True)
    assert refresh()[0]["claim"].sources==("a","b")
    denied.add("a")
    assert refresh()[0]["claim"].sources==("c",)
    assert calls[-1]=="equivalent"
    denied.add("c")
    assert refresh()[0]=={}
    assert refresh()[1]==set()
    with pytest.raises(PermissionError):
        turn.refresh(items,lambda _:True,lambda:False)


def test_temporal_matrix(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"tests"))
    from benchmarks.task2.temporal import run
    results=run()
    assert [r["status"] for r in results["timeline"]]==["exact_empty","exact","exact","exact"]
    assert not any(r["released"] for r in results["controls"])
