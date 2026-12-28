"""Controlled acceptance corpus for document_extraction: real PDFs generated at test time (no binaries committed).

``python tests/document_corpus.py`` prints the measured acceptance results as JSON.
"""

import hashlib
import io

TABLE = [["Service", "Owner", "Sev"], ["auth", "alice", "2"], ["billing", "bob", "1"], ["search", "carol", "3"]]
TEXT_1 = ("Quarterly incident review", "Second line of the first block.")
TEXT_2 = "A separate paragraph below."
PAGE_TWO = ["Page two text.", "Escalation contacts are listed on page three."]
PAGE_THREE_TABLE = [["Region", "Primary", "Backup"], ["eu-west", "dana", "erin"], ["us-east", "frank", ""]]


def images():
    from PIL import Image
    png = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(png, "PNG")
    jpeg = io.BytesIO()
    Image.new("RGB", (32, 24), (10, 120, 200)).save(jpeg, "JPEG", quality=90)
    gray = io.BytesIO()
    Image.new("L", (16, 8), 77).save(gray, "PNG")
    return png.getvalue(), jpeg.getvalue(), gray.getvalue()


def _table(c, rows, left, top, width=100, height=30):
    xs = [left + width * i for i in range(len(rows[0]) + 1)]
    ys = [top - height * i for i in range(len(rows) + 1)]
    for x in xs:
        c.line(x, ys[0], x, ys[-1])
    for y in ys:
        c.line(xs[0], y, xs[-1], y)
    for r, row in enumerate(rows):
        for k, text in enumerate(row):
            if text:
                c.drawString(xs[k] + 4, ys[r] - 20, text)


def report(variant: str = "v1", *, encrypt: bool = False) -> bytes:
    """Three-page report: text blocks, two ruled tables, PNG/JPEG/grayscale images, a vector box diagram."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    png, jpeg, gray = images()
    out = io.BytesIO()
    kwargs = {}
    if encrypt:
        from reportlab.lib import pdfencrypt
        kwargs["encrypt"] = pdfencrypt.StandardEncryption("user-secret", "owner-secret", canPrint=0)
    c = canvas.Canvas(out, pagesize=A4, invariant=1, **kwargs)
    c.setFont("Helvetica", 12)
    c.drawString(72, 800, TEXT_1[0])
    c.drawString(72, 784, TEXT_1[1])
    c.drawString(72, 740, TEXT_2 if variant == "v1" else "A revised paragraph below.")
    _table(c, TABLE, 72, 690)
    c.drawImage(ImageReader(io.BytesIO(png)), 72, 450, 80, 60)
    c.drawImage(ImageReader(io.BytesIO(jpeg)), 200, 450, 64, 48)
    c.rect(300, 300, 80, 40)
    c.rect(450, 300, 80, 40)
    c.line(380, 320, 450, 320)
    c.line(440, 325, 450, 320)
    c.line(440, 315, 450, 320)
    c.showPage()
    c.setFont("Helvetica", 12)
    c.drawString(72, 800, PAGE_TWO[0])
    c.drawString(72, 700, PAGE_TWO[1])
    c.drawImage(ImageReader(io.BytesIO(gray)), 72, 500, 32, 16)
    c.showPage()
    c.setFont("Helvetica", 12)
    _table(c, PAGE_THREE_TABLE, 72, 760)
    c.showPage()
    c.save()
    return out.getvalue()


def scanned() -> bytes:
    """A 'scanned' page: an image and no text layer. Nothing may be claimed about its text."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    picture = io.BytesIO()
    Image.new("RGB", (60, 80), (250, 250, 250)).save(picture, "JPEG", quality=80)
    out = io.BytesIO()
    c = canvas.Canvas(out, invariant=1)
    c.drawImage(ImageReader(io.BytesIO(picture.getvalue())), 0, 0, 595, 842)
    c.showPage()
    c.save()
    return out.getvalue()


def measure() -> dict:
    """Measured acceptance results on the corpus (what docs/phase2-document-extraction-arnold.md reports)."""
    import tempfile
    import os
    from document_extraction import DocumentRef, DocumentStore, EvidenceKind
    from document_extraction import pdf
    allow = lambda tenant, source, resource: tenant == "tenant-a"   # noqa: E731
    data = report()
    png, jpeg, gray = images()
    results = {"corpus_sha256": hashlib.sha256(data).hexdigest(), "corpus_bytes": len(data)}
    with tempfile.TemporaryDirectory() as directory:
        stores = [DocumentStore(os.path.join(directory, f"s{i}.sqlite")) for i in (1, 2)]
        ref = DocumentRef("tenant-a", "github-source-v1:acme", "docs/report.pdf")
        ingests = [s.ingest(ref, data) for s in stores]
        views = [s.evidence(ref.tenant, ref.source_instance, ref.document_id, ingests[i].revision_id, allow)
                 for i, s in enumerate(stores)]
        first = views[0]
        kinds = {}
        for view in first:
            kinds[view.item.kind.value] = kinds.get(view.item.kind.value, 0) + 1
        results["pages"] = ingests[0].status.value, len([v for v in first if v.item.kind is EvidenceKind.PAGE])
        results["items_by_kind"] = dict(sorted(kinds.items()))
        expected_cells = {(1, r, k): t for r, row in enumerate(TABLE) for k, t in enumerate(row)}
        expected_cells |= {(3, r, k): t for r, row in enumerate(PAGE_THREE_TABLE) for k, t in enumerate(row)}
        got = {(v.item.page, v.item.content["row"], v.item.content["column"]): v.item.content["text"]
               for v in first if v.item.kind is EvidenceKind.TABLE_CELL}
        results["table_cells"] = {"expected": len(expected_cells), "extracted": len(got),
                                  "exact": sum(got.get(k) == t for k, t in expected_cells.items())}
        tables = [v.item.content["rows"] for v in first if v.item.kind is EvidenceKind.TABLE]
        results["tables_exact"] = [tables == [TABLE, PAGE_THREE_TABLE]]
        texts = [v.item.content["text"] for v in first if v.item.kind is EvidenceKind.TEXT_BLOCK]
        expected_texts = ["\n".join(TEXT_1), TEXT_2, *PAGE_TWO]
        results["text_blocks"] = {"expected": len(expected_texts), "exact": sum(t in texts for t in expected_texts),
                                  "table_text_leaked": sum(any(c in t.split() for c in ("alice", "dana"))
                                                           for t in texts)}
        imgs = [v for v in first if v.item.kind is EvidenceKind.IMAGE]
        from PIL import Image
        decoded = [Image.open(io.BytesIO(v.blob)) for v in imgs]
        results["images"] = {
            "extracted": len(imgs),
            "jpeg_byte_identical": sum(v.blob == jpeg for v in imgs),
            "png_pixels_exact": sum(d.mode == "RGB" and d.size == (40, 30) and d.getpixel((5, 5)) == (200, 30, 30)
                                    for d in decoded),
            "gray_pixels_exact": sum(d.mode == "L" and d.size == (16, 8) and d.getpixel((3, 3)) == 77
                                     for d in decoded),
            "interpreted": sum(v.item.content["interpretation"] is not None for v in imgs)}
        results["drawing_regions"] = [v.item.content["primitives"] for v in first
                                      if v.item.kind is EvidenceKind.DRAWING_REGION]
        results["locator_stability"] = {
            "independent_stores_identical": [v.to_json() for v in views[0]] == [v.to_json() for v in views[1]],
            "reingest_created_revision": stores[0].ingest(ref, data).created_revision,
            "reprocess_created_extraction": stores[0].reprocess(ref, ingests[0].revision_id).created_extraction}
        for s in stores:
            s.close()
    results["extractor"] = pdf.extractor_identity().to_json()
    return results


if __name__ == "__main__":
    import json
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    print(json.dumps(measure(), indent=2, sort_keys=True))
