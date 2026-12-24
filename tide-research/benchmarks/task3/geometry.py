"""New development probes and unmodified transfer generator."""
from io import BytesIO
import json
from pathlib import Path
from benchmarks.task2.transfer import run,DocumentStore,issue,AUTH,structure


def draw(style):
    from reportlab.pdfgen.canvas import Canvas
    data=BytesIO()
    c=Canvas(data,pagesize=(500,400),invariant=1)
    for name,x,y in (("Reader",30,200),("Store",340,100)):
        c.rect(x,y,100,60)
        c.drawString(x+10,y+20,name)
    path=c.beginPath()
    path.moveTo(130,230)
    path.lineTo(230,230)
    path.lineTo(230,130)
    path.lineTo(339 if style=="gap" else 340,130)
    c.drawPath(path)
    if style!="plain":
        c.line(330,125,340,130)
        c.line(330,135,340,130)
    if style=="branch":
        c.line(230,230,330,250)
    c.showPage()
    c.save()
    return data.getvalue()


def measure():
    rows=[]
    store=DocumentStore(":memory:")
    try:
        for style in ("forward","plain","gap","branch"):
            p=issue(store,AUTH,{style:draw(style)})
            d=structure(p.acquire(AUTH.principal),p.geometry[0],1)
            actual=[(e.start,e.end,e.direction) for e in d.connections]
            expected=[("Reader","Store","forward" if style=="forward" else "undirected")] if style in ("forward","plain") else []
            rows.append(dict(style=style,actual=actual,expected=expected,withheld=d.uncertain,
                             labels=sorted(v for _,v in d.labels),correct=expected==actual and d.uncertain==bool(not expected)))
    finally:
        store.close()
    return rows


if __name__=="__main__":
    transfer=run()
    assert transfer==json.loads(Path(__file__).parents[1].joinpath("task2/transfer-results.json").read_bytes())
    data=measure()
    print(data)
    with Path(__file__).with_name("geometry.json").open("x") as f:
        json.dump(dict(transfer=transfer,development=data),f,indent=2)
