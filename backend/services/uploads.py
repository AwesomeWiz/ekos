"""Bounded multipart intake. Only server-generated paths reach the worker."""
import base64
import json
import re
from importlib.util import find_spec
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from python_multipart import MultipartParser
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool

from config.settings import settings as cfg


def limits():
    mb = 1024**2
    types = dict(txt=cfg.ATTACHMENT_TEXT_MB, md=cfg.ATTACHMENT_TEXT_MB, csv=cfg.ATTACHMENT_CSV_MB)
    if find_spec("document_extraction") and find_spec("pdfplumber"):
        types["pdf"] = cfg.ATTACHMENT_PDF_MB
    if find_spec("PIL"):
        types.update(dict.fromkeys(("png", "jpg", "jpeg", "webp"), cfg.ATTACHMENT_IMAGE_MB))
    return dict(types={k: min(v, cfg.ATTACHMENT_TOTAL_MB)*mb for k,v in types.items()},
                count=cfg.ATTACHMENT_COUNT, total=cfg.ATTACHMENT_TOTAL_MB*mb,
                pages=cfg.ATTACHMENT_PAGES, pixels=cfg.ATTACHMENT_PIXELS,
                items=cfg.ATTACHMENT_ITEMS, rows=cfg.ATTACHMENT_ROWS,
                uploadSeconds=cfg.ATTACHMENT_UPLOAD_SECONDS, workSeconds=cfg.ATTACHMENT_WORK_SECONDS,
                memory=cfg.ATTACHMENT_WORK_MB*mb)


def check(condition, code=422):
    if not condition:
        raise HTTPException(code)


class Intake:
    def __init__(self, folder, policy):
        self.folder, self.policy = Path(folder), policy
        self.files, self.fields = [], {}
        self.total = 0
        self.handle = None
        self.complete = False

    def start(self):
        self.header = bytearray()
        self.field = bytearray()
        self.data = bytearray()
        self.disposition = None
        self.header_bytes = 0

    def append(self, target, data, start, end):
        self.header_bytes += end-start
        check(self.header_bytes <= 4096)
        target.extend(data[start:end])

    def header_end(self):
        if self.field.lower() == b"content-disposition":
            check(self.disposition is None)
            self.disposition = bytes(self.header)
        self.header.clear()
        self.field.clear()

    def headers_done(self):
        kind, opts = parse_options_header(self.disposition)
        check(kind == b"form-data")
        self.key = opts[b"name"].decode()
        if self.key == "files":
            self.open_file(opts[b"filename"].decode())
        else:
            check(self.key in ("question", "conversation") and self.key not in self.fields and b"filename" not in opts)

    def open_file(self, name):
        check(isinstance(name, str) and re.fullmatch(r'[^\\/:<>|\x00-\x1f]{1,120}', name))
        check(len(self.files) < self.policy["count"], 413)
        check(all(f["name"].casefold() != name.casefold() for f in self.files))
        ext = Path(name).suffix[1:].lower()
        check(ext in self.policy["types"])
        self.maximum = self.policy["types"][ext]
        path = self.folder / str(len(self.files))
        self.handle = path.open("xb")
        self.files.append(dict(name=name, path=str(path)))

    def part_data(self, data, start, end):
        size = end-start
        if self.handle:
            self.total += size
            check(self.total <= self.policy["total"] and self.handle.tell()+size <= self.maximum, 413)
            self.handle.write(memoryview(data)[start:end])
        else:
            check(len(self.data)+size <= 8000)
            self.data.extend(data[start:end])

    def finish(self):
        if self.handle:
            check(self.handle.tell())
            self.handle.close()
            self.handle = None
        else:
            self.fields[self.key] = self.data.decode()

    def legacy(self, raw):
        # Compatibility with small existing JSON clients. Never accept client paths.
        body = json.loads(raw)
        self.fields = {k:body[k] for k in ("conversation", "question")}
        for f in body["files"]:
            self.open_file(f["name"])
            data = base64.b64decode(f["data"], validate=True)
            self.part_data(data, 0, len(data))
            self.finish()
        self.complete = True

    async def receive(self, request):
        try:
            kind, params = parse_options_header(request.headers.get("content-type"))
            maximum = self.policy["total"] + 128*1024
            parser = None
            if kind == b"multipart/form-data":
                boundary = params[b"boundary"]
                check(0 < len(boundary) <= 70)
                parser = MultipartParser(boundary, {
                    "on_part_begin": self.start,
                    "on_header_field": lambda *a: self.append(self.field, *a),
                    "on_header_value": lambda *a: self.append(self.header, *a),
                    "on_header_end": self.header_end, "on_headers_finished": self.headers_done,
                    "on_part_data": self.part_data, "on_part_end": self.finish,
                    "on_end": lambda: setattr(self, "complete", True)})
            elif kind == b"application/json":
                maximum = min(maximum, 3*1024**2)
                raw = bytearray()
            else:
                raise HTTPException(415)
            check(int(request.headers.get("content-length", 0)) <= maximum, 413)
            received = 0
            async for chunk in request.stream():
                received += len(chunk)
                check(received <= maximum, 413)
                if parser:
                    if chunk:
                        await run_in_threadpool(parser.write, chunk)
                else:
                    raw.extend(chunk)
            if parser:
                parser.finalize()
            else:
                await run_in_threadpool(self.legacy, raw)
            check(self.complete and self.files)
            check(isinstance(self.fields["question"], str) and 0 < len(self.fields["question"]) <= 2000)
            check(isinstance(self.fields["conversation"], str))
            UUID(self.fields["conversation"])
            return dict(**self.fields, files=self.files)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError, IndexError):
            raise HTTPException(422) from None
        finally:
            if self.handle:
                self.handle.close()
