"""Measure structural answer coverage on Arnold's separately authored generator."""
from pathlib import Path
import json
from document_extraction import DocumentStore
import diagram_qualification_corpus as corpus
from benchmarks.task2.fixtures import issue
from benchmarks.conversation.evaluate_v2 import AUTH
from intelligence.physical_evidence import structure


def run():
    rows=[]
    store=DocumentStore(":memory:")
    try:
        for kind,pages in corpus.DOCUMENTS.items():
            provider=issue(store,AUTH,{kind:corpus.build(kind)})
            snap=provider.acquire(AUTH.principal)
            geo,=provider.geometry
            for number,page in enumerate(pages,1):
                try:
                    diagram=structure(snap,geo,number)
                    status="uncertain" if diagram.uncertain else "candidate"
                    edges=len(diagram.connections)
                except PermissionError:
                    status,edges="incomplete locator mapping",0
                rows.append(dict(kind=kind,page=number,label=page.name,status=status,edges=edges,
                                 primitives=sum(p.page==number for p in geo.primitives)))
    finally:
        store.close()
    return rows


if __name__=="__main__":
    result=run()
    with Path(__file__).with_name("transfer-results.json").open("x") as stream:
        json.dump(result,stream,indent=2)
