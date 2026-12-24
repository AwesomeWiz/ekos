"""Test-only PDF authorship and explicit immutable fixture authority. No external data."""
from io import BytesIO
from dataclasses import replace
from hashlib import sha256

from intelligence.eligible_snapshot import Observation, FixtureProvider, manifest
from intelligence.physical_evidence import project, reference
from tide.model import SourceReference


def pdf_bytes(style="forward", rows=None, second=False):
    from reportlab.pdfgen.canvas import Canvas
    from document_corpus import _table
    buf = BytesIO()
    c = Canvas(buf,invariant=1,pagesize=(600,800))
    c.drawString(45,750,"Relay manual")
    c.drawString(330,750,"Café metrics")
    _table(c, rows or [["Team","Cost","Costs"],["east","10.50 USD","1"],["west","21 USD","3"]],45,700)
    if second:
        _table(c,[["Cost","Tax"],["5 USD","1 USD"]],45,450)
    c.showPage()
    c.setLineWidth(1)
    c.rect(50,500,100,60)
    c.rect(300,500,100,60)
    c.drawString(65,525,"Relay")
    c.drawString(310,525,"Relay" if style=="repeat" else "Queue")
    if style=="curve":
        c.bezier(150,530,200,550,220,520,300,530)
    elif style=="segments":
        c.line(150,530,225,530)
        c.line(225,530,300,530)
    else:
        c.line(150,530,300,530)
    if style!="plain":
        c.line(290,525,300,530)
        c.line(290,535,300,530)
    if style=="both":
        c.line(160,525,150,530)
        c.line(160,535,150,530)
    if style in ("nested","overlap","touch"):
        c.rect({"nested":60,"overlap":120,"touch":150}[style],500,40,40)
    if style=="crossing":
        c.rect(180,620,90,50)
        c.rect(180,390,90,50)
        c.drawString(190,640,"Audit")
        c.drawString(190,410,"Cache")
        c.line(225,620,225,440)
    if style=="rotated":
        c.saveState()
        c.translate(95,510)
        c.rotate(90)
        c.drawString(0,0,"X")
        c.restoreState()
    if style=="crop":
        c.setCropBox((0,0,250,600))
    if style=="mixed":
        from document_corpus import images
        from reportlab.lib.utils import ImageReader
        picture = ImageReader(BytesIO(images()[0]))
        for x in (10,100):
            c.drawImage(picture,x,150,50,50)
    c.showPage()
    c.showPage()
    c.save()
    return buf.getvalue()


def issue(store, auth, documents, metadata=()):
    """Trusted fixture builder only. Enumerate synthetic native resources before consumer reads."""
    from document_extraction import DocumentRef, pdf
    from document_extraction.geometry import extract_geometry
    edges,views,geometry,checks = {},[],[],[]
    for name,data in documents.items():
        ref = DocumentRef(auth.principal.tenant,"fixture",name)
        rev = store.ingest(ref,data)
        assert not store.ingest(ref,data).created_revision
        assert rev.sha256==sha256(data).hexdigest()
        # Match the store's pinned identity and locator inventory.
        extraction = pdf.extract(data,rev.extraction_id)
        assert extraction.status.value=="complete"
        allowed = {ref.parent_resource} | {ref.parent_resource+"#"+i.locator for i in extraction.items}
        def policy(tenant,source,key,allowed=allowed):
            return tenant==auth.principal.tenant and source=="fixture" and key in allowed
        rows = store.evidence(ref.tenant,ref.source_instance,name,rev.revision_id,policy)
        assert {v.item.locator for v in rows}=={v.locator for v in extraction.items}
        checks.append((ref,rev,policy))
        views.extend(rows)
        parent = SourceReference("fixture",rev.revision_id,ref.parent_resource)
        edges[parent]=()
        loc = {v.item.locator:reference(v) for v in rows}
        paths = {v.item.path:reference(v) for v in rows}
        for v in rows:
            edges[reference(v)] = (parent,) if not v.item.parent else (loc[v.item.parent],)
        geo = extract_geometry(data,rev.revision_id,expected_sha256=rev.sha256)
        geometry.append(geo)
        for part in (*geo.text,*geo.primitives):
            path = part.group if hasattr(part,"group") else part.v1_path
            if path in paths:
                edges[SourceReference("fixture",geo.extraction_id,part.id)] = (paths[path],)
    for i in metadata:
        edges[i.source]=()
    obs = Observation(auth,"publication","generation",1000,True,frozenset(edges),tuple(edges.items()),
                      frozenset([v.item.locator for v in views]+[i.locator for i in metadata]),
                      "projection",frozenset(g.digest for g in geometry))
    def current():
        from document_extraction import DocumentUnavailable
        try:
            return all(store.current_revision(r.tenant,r.source_instance,r.document_id,p)==v.revision_id
                       for r,v,p in checks)
        except DocumentUnavailable:
            return False
    items = project(views,obs)+tuple(metadata)
    obs = replace(obs,item_digests=manifest(items))
    return FixtureProvider(obs,items,lambda principal:obs if principal==auth.principal else None,
                           lambda:100,current,geometry)
