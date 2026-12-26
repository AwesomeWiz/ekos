"""Isolated request-local inspection. Never publish, invoke a model or load remote data."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import UUID


def require(ok):
    if not ok:
        raise ValueError("Unsupported attachment")


def restrict_memory(limit):
    if os.name != "nt":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        return
    # JobObjectExtendedLimitInformation, JOB_OBJECT_LIMIT_PROCESS_MEMORY.
    import ctypes as c
    from ctypes import wintypes as w

    class Basic(c.Structure):
        _fields_ = [("times", c.c_longlong*2), ("flags", w.DWORD), ("working", c.c_size_t*2),
                    ("active", w.DWORD), ("affinity", c.c_size_t), ("priority", w.DWORD), ("sched", w.DWORD)]

    class Extended(c.Structure):
        _fields_ = [("basic", Basic), ("io", c.c_ulonglong*6), ("process", c.c_size_t),
                    ("remaining", c.c_size_t*3)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    info = Extended()
    info.basic.flags = 0x100
    info.process = limit
    require(job and kernel.SetInformationJobObject(job, 9, c.byref(info), c.sizeof(info)))
    require(kernel.AssignProcessToJobObject(job, w.HANDLE(-1)))


def text_rows(path, ext, policy):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        def lines():
            while line := stream.readline(131073):
                require(len(line) <= 131072 and not re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", line))
                yield line
        if ext == "csv":
            width = None
            for n, row in enumerate(csv.reader(lines(), strict=True), 1):
                width = width or len(row)
                require(1 < width == len(row) <= 64 and n <= policy["rows"])
                yield f"row {n}", " | ".join(row), f"row-{n}"
        else:
            for n, line in enumerate(lines(), 1):
                require(n <= policy["rows"])
                yield f"line {n}", line.rstrip("\r\n"), f"line-{n}"


def pdf_rows(path, revision, policy):
    from document_extraction import pdf
    from document_extraction.store import extraction_id
    limits = pdf.Limits(max_bytes=policy["types"]["pdf"], max_pages=policy["pages"],
                        max_items=policy["items"], max_image_pixels=policy["pixels"])
    parsed = pdf.extract(path.read_bytes(), extraction_id(revision, pdf.extractor_identity(limits)), limits)
    require(parsed.page_count and not parsed.failures)
    parsed.blobs.clear()
    for item in parsed.items:
        if item.kind.value in ("text_block", "table_cell"):
            label = f"page {item.page}"
            if item.kind.value == "table_cell":
                label += f", table {item.path[3]+1}, row {item.path[5]+1}, column {item.path[6]+1}"
            yield label, item.content["text"], item.locator


def validate_image(path, ext, policy):
    from PIL import Image
    fmt = "JPEG" if ext == "jpg" else ext.upper()
    with Image.open(path, formats=[fmt]) as image:
        require(image.width*image.height <= policy["pixels"] and max(image.size) <= 16384)
        require(not getattr(image, "is_animated", False))
        image.verify()
    with Image.open(path, formats=[fmt]) as image:
        image.load()


def inspect(tenant, principal, mode, request, policy):
    instance = f'{mode}-{principal}-{UUID(request["conversation"])}'
    terms = set(re.findall(r"\w+", request["question"].casefold())) - set("what is are in the of a and for on how does which who".split())
    digests, best, inventory = set(), [], []
    images = 0
    total = 0
    require(0 < len(request["files"]) <= policy["count"])
    for f in request["files"]:
        name, path = f["name"], Path(f["path"])
        ext = Path(name).suffix[1:].lower()
        size = path.stat().st_size
        total += size
        require(0 < size <= policy["types"][ext] and total <= policy["total"])
        with path.open("rb") as stream:
            signature = stream.read(8)
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(digest not in digests)
        digests.add(digest)
        revision = digest
        if ext == "pdf":
            require(signature.startswith(b"%PDF-"))
            from document_extraction import DocumentRef
            revision = DocumentRef(tenant, instance, name).revision_id(1, digest)
            rows = pdf_rows(path, revision, policy)
        elif ext in ("txt", "md", "csv"):
            require(not signature.startswith((b"%PDF", b"PK\x03\x04", b"MZ")))
            rows = text_rows(path, ext, policy)
        else:
            validate_image(path, ext, policy)
            images += 1
            rows = ()
        units = 0
        nonempty = False
        for label, content, locator in rows:
            units += 1
            nonempty |= bool(content.strip())
            if mode == "library":
                continue
            score = len(terms.intersection(re.findall(r"\w+", content[:500].casefold())))
            if score and (len(best) < 5 or score > best[-1][0]):
                best.append((score, dict(title=f"{name} · {label}", snippet=content[:500], source="attachment",
                                         entity_type="excerpt", locator=locator, revision=revision, sha256=digest)))
                best.sort(key=lambda x: -x[0])
                del best[5:]
        if ext in ("txt", "md", "csv"):
            require(nonempty)
        inventory.append(dict(name=name, sha256=digest, revision=revision, bytes=size, units=units))
    answer = "Matching excerpts" if best else "No matching text. Try a term from the file."
    if images == len(inventory):
        answer = "Image preview only. Visual analysis is unavailable."
    elif images:
        answer += " Images are preview only."
    return dict(answer=answer, sources=[s for _, s in best], inventory=inventory, graph_context=[], cited_evidence=False)


if __name__ == "__main__":
    args = json.load(sys.stdin)
    restrict_memory(args[-1]["memory"])
    print(json.dumps(inspect(*args)))
