"""Immutable document revisions, extractions and evidence items, with deny-by-default authorized reads.

Every read is evaluated at read time against a caller-supplied authorizer for BOTH the parent document resource
and the derivative resource; nothing is cached, so a revocation takes effect at the next read. All refusals are
a single ``DocumentUnavailable`` whose message is identical whatever the cause (no existence oracle); the cause
is kept on ``.reason`` for audit logs only and must not be shown to the principal.

This is the controlled extraction store. It does not deliver evidence: delivery remains gated behind the
certified ACL pin and C-17 seal of ``tide.document_access.document`` (see ``adapters.delivery_locator``).
"""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import sqlite3
from typing import Callable, Iterator

from .model import (AuthorizationBinding, ContentFailure, DocumentRef, DocumentState, EvidenceItem, EvidenceKind,
                    EvidenceView, ExtractionStatus, ExtractorIdentity, INTERFACE_VERSION, Region, RevisionState,
                    derivative_bytes, extraction_id)
from . import pdf

Authorizer = Callable[[str, str, str], bool]   # (tenant, source_instance, resource) -> exactly True to allow

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    tenant TEXT NOT NULL, source_instance TEXT NOT NULL, document_id TEXT NOT NULL,
    canonical_key TEXT, state TEXT NOT NULL CHECK (state IN ('active', 'withdrawn')),
    PRIMARY KEY (tenant, source_instance, document_id));
CREATE TABLE IF NOT EXISTS blobs (
    tenant TEXT NOT NULL, sha256 TEXT NOT NULL, bytes BLOB NOT NULL, PRIMARY KEY (tenant, sha256));
CREATE TABLE IF NOT EXISTS revisions (
    revision_id TEXT PRIMARY KEY, tenant TEXT NOT NULL, source_instance TEXT NOT NULL, document_id TEXT NOT NULL,
    sequence INTEGER NOT NULL, sha256 TEXT NOT NULL, byte_length INTEGER NOT NULL, media_type TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('current', 'superseded', 'withdrawn')),
    UNIQUE (tenant, source_instance, document_id, sequence),
    FOREIGN KEY (tenant, source_instance, document_id) REFERENCES documents);
CREATE TABLE IF NOT EXISTS extractions (
    extraction_id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES revisions, extractor TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('complete', 'partial', 'failed')), page_count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS failures (
    extraction_id TEXT NOT NULL REFERENCES extractions, ordinal INTEGER NOT NULL, page INTEGER, code TEXT NOT NULL,
    detail TEXT NOT NULL, PRIMARY KEY (extraction_id, ordinal));
CREATE TABLE IF NOT EXISTS items (
    locator TEXT PRIMARY KEY, extraction_id TEXT NOT NULL REFERENCES extractions, ordinal INTEGER NOT NULL,
    kind TEXT NOT NULL, page INTEGER, path TEXT NOT NULL, parent TEXT, region TEXT, content TEXT NOT NULL,
    derivative_sha256 TEXT NOT NULL, blob_sha256 TEXT, UNIQUE (extraction_id, ordinal));
CREATE TABLE IF NOT EXISTS store_epoch (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1), epoch INTEGER NOT NULL);
INSERT OR IGNORE INTO store_epoch VALUES (1, 0);
CREATE TABLE IF NOT EXISTS revision_epochs (
    revision_id TEXT PRIMARY KEY REFERENCES revisions, epoch INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS blobs_immutable BEFORE UPDATE ON blobs BEGIN SELECT RAISE(ABORT, 'immutable'); END;
CREATE TRIGGER IF NOT EXISTS items_immutable BEFORE UPDATE ON items BEGIN SELECT RAISE(ABORT, 'immutable'); END;
CREATE TRIGGER IF NOT EXISTS revision_bytes_immutable BEFORE UPDATE OF sha256, byte_length, sequence, revision_id
    ON revisions BEGIN SELECT RAISE(ABORT, 'immutable'); END;
"""


class DocumentUnavailable(Exception):
    """Uniform refusal. ``reason`` is for the audit log, never for the principal."""

    def __init__(self, reason: str):
        super().__init__("Document evidence is unavailable.")
        self.reason = reason


class DocumentWithdrawn(Exception):
    """Ingestion refused: the document was withdrawn (ingestion is a privileged pipeline operation)."""


class PublicationRefused(Exception):
    """``publish`` refused the request; nothing was written. ``reason`` is one of: ``exists`` (create of a
    document that has a current revision), ``stale_prior`` (the prior revision or digest is not current),
    ``digest_mismatch`` (the bytes do not match the declared SHA-256), ``too_large`` (over the byte budget),
    ``incomplete`` (extraction was partial or failed and completeness was required), ``withdrawn``."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"Publication refused: {reason}.")
        self.reason, self.detail = reason, detail


@dataclass(frozen=True, slots=True)
class PublicationReceipt:
    """The canonical result of a durable publication (create, replace or idempotent replay)."""

    tenant: str
    source_instance: str
    document_id: str
    revision_id: str
    revision_sequence: int
    sha256: str
    previous_revision: str | None    # the revision this publication superseded (None for a create or a replay)
    extraction_id: str
    status: ExtractionStatus
    page_count: int
    locators: tuple[tuple[str, int], ...]   # (evidence kind, count), sorted
    observed_epoch: int              # store epoch at which this revision became (or was found) current
    created: bool                    # False: idempotent replay of the current revision


@dataclass(frozen=True, slots=True)
class IngestResult:
    revision_id: str
    revision_sequence: int
    sha256: str
    extraction_id: str
    status: ExtractionStatus
    created_revision: bool          # False: identical bytes to the current revision (idempotent re-ingestion)
    created_extraction: bool        # False: this extractor already processed this revision
    duplicate_revisions: tuple[str, ...]   # same bytes elsewhere in the SAME tenant (pipeline-only fact)
    failures: tuple[ContentFailure, ...]


@dataclass(frozen=True, slots=True)
class EvidenceRequest:
    tenant: str
    source_instance: str
    document_id: str
    revision_id: str
    locator: str


class DocumentStore:
    def __init__(self, path: str, limits: pdf.Limits = pdf.Limits()):
        self.limits = limits
        self.connection = sqlite3.connect(path, isolation_level=None)
        self.connection.execute("PRAGMA foreign_keys = ON")
        if path != ":memory:":
            self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript(SCHEMA)

    def close(self) -> None:
        self.connection.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        c = self.connection
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
        except BaseException:
            c.execute("ROLLBACK")
            raise
        c.execute("COMMIT")

    # ----------------------------------------------------------------- ingestion (privileged pipeline)
    def ingest(self, ref: DocumentRef, data: bytes, media_type: str = "application/pdf") -> IngestResult:
        if type(data) is not bytes:
            raise TypeError("Document content must be bytes.")
        sha = hashlib.sha256(data).hexdigest()
        extractor = pdf.extractor_identity(self.limits)
        with self._write() as c:
            doc = c.execute("SELECT state, canonical_key FROM documents WHERE tenant=? AND source_instance=? "
                            "AND document_id=?", (ref.tenant, ref.source_instance, ref.document_id)).fetchone()
            if doc is None:
                c.execute("INSERT INTO documents VALUES (?,?,?,?,?)", (ref.tenant, ref.source_instance,
                                                                      ref.document_id, ref.canonical_key, "active"))
            elif doc[0] == DocumentState.WITHDRAWN:
                raise DocumentWithdrawn(ref.document_id)
            elif doc[1] != ref.canonical_key:
                raise ValueError("The canonical key of a document cannot change.")
            current = c.execute("SELECT revision_id, sequence, sha256 FROM revisions WHERE tenant=? AND "
                                "source_instance=? AND document_id=? AND state='current'",
                                (ref.tenant, ref.source_instance, ref.document_id)).fetchone()
            created_revision = current is None or current[2] != sha
            if created_revision:
                sequence = 1 if current is None else current[1] + 1
                revision = ref.revision_id(sequence, sha)
                if current is not None:
                    c.execute("UPDATE revisions SET state='superseded' WHERE revision_id=?", (current[0],))
                c.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (ref.tenant, sha, data))
                c.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?,?)",
                          (revision, ref.tenant, ref.source_instance, ref.document_id, sequence, sha, len(data),
                           media_type, "current"))
            else:
                revision, sequence = current[0], current[1]
            created_extraction, extraction, status, failures = self._extract(c, ref.tenant, revision, data,
                                                                             extractor)
            duplicates = tuple(r for (r,) in c.execute(
                "SELECT revision_id FROM revisions WHERE tenant=? AND sha256=? AND revision_id<>? "
                "ORDER BY revision_id", (ref.tenant, sha, revision)))
        return IngestResult(revision, sequence, sha, extraction, status, created_revision, created_extraction,
                            duplicates, failures)

    # ----------------------------------------------------------------- durable publication (compare-and-swap)
    @staticmethod
    def _bump_epoch(c) -> int:
        c.execute("UPDATE store_epoch SET epoch = epoch + 1 WHERE singleton = 1")
        return c.execute("SELECT epoch FROM store_epoch WHERE singleton = 1").fetchone()[0]

    def epoch(self) -> int:
        return self.connection.execute("SELECT epoch FROM store_epoch WHERE singleton = 1").fetchone()[0]

    def publish(self, ref: DocumentRef, data: bytes, *, prior_revision: str | None, prior_sha256: str | None = None,
                expected_sha256: str | None = None, media_type: str = "application/pdf",
                require_complete: bool = True) -> PublicationReceipt:
        """Create (``prior_revision=None``) or replace the current revision of ``ref`` in one transaction.

        Compare-and-swap: a replace must name the current revision (and, if given, its SHA-256), otherwise
        ``stale_prior``. ``expected_sha256`` verifies the transferred bytes. Input over the byte budget, and
        (with ``require_complete``) a partial or failed extraction, are refused and NOTHING is written: no
        revision, blob, extraction or epoch. Re-sending the bytes of the current revision with the prior that
        produced it (or the current revision itself) is an idempotent replay with ``created=False``.
        """
        if type(data) is not bytes:
            raise TypeError("Document content must be bytes.")
        sha = hashlib.sha256(data).hexdigest()
        if expected_sha256 is not None and expected_sha256 != sha:
            raise PublicationRefused("digest_mismatch")
        if len(data) > self.limits.max_bytes:
            raise PublicationRefused("too_large", str(len(data)))
        extractor = pdf.extractor_identity(self.limits)
        with self._write() as c:
            doc = c.execute("SELECT state, canonical_key FROM documents WHERE tenant=? AND source_instance=? "
                            "AND document_id=?", (ref.tenant, ref.source_instance, ref.document_id)).fetchone()
            if doc is not None and doc[0] == DocumentState.WITHDRAWN:
                raise PublicationRefused("withdrawn")
            if doc is not None and doc[1] != ref.canonical_key:
                raise ValueError("The canonical key of a document cannot change.")
            current = c.execute("SELECT revision_id, sequence, sha256 FROM revisions WHERE tenant=? AND "
                                "source_instance=? AND document_id=? AND state='current'",
                                (ref.tenant, ref.source_instance, ref.document_id)).fetchone()
            if current is not None and current[2] == sha:
                predecessor = c.execute("SELECT revision_id FROM revisions WHERE tenant=? AND source_instance=? AND "
                                        "document_id=? AND sequence=?", (ref.tenant, ref.source_instance,
                                                                         ref.document_id, current[1] - 1)).fetchone()
                if prior_revision in (current[0], predecessor[0] if predecessor else None):
                    created, extraction, status, _ = self._extract(c, ref.tenant, current[0], data, extractor)
                    if require_complete and status is not ExtractionStatus.COMPLETE:
                        raise PublicationRefused("incomplete", status.value)
                    return self._receipt(c, ref, current[0], current[1], sha, None, extraction, status, False,
                                         self.epoch_of(c, current[0]))
                raise PublicationRefused("stale_prior")
            if prior_revision is None and current is not None:
                raise PublicationRefused("exists")
            if prior_revision is not None and (current is None or current[0] != prior_revision
                                               or (prior_sha256 is not None and current[2] != prior_sha256)):
                raise PublicationRefused("stale_prior")
            if doc is None:
                c.execute("INSERT INTO documents VALUES (?,?,?,?,?)", (ref.tenant, ref.source_instance,
                                                                      ref.document_id, ref.canonical_key, "active"))
            sequence = 1 if current is None else current[1] + 1
            revision = ref.revision_id(sequence, sha)
            if current is not None:
                c.execute("UPDATE revisions SET state='superseded' WHERE revision_id=?", (current[0],))
            c.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (ref.tenant, sha, data))
            c.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?,?)",
                      (revision, ref.tenant, ref.source_instance, ref.document_id, sequence, sha, len(data),
                       media_type, "current"))
            _, extraction, status, _ = self._extract(c, ref.tenant, revision, data, extractor)
            if require_complete and status is not ExtractionStatus.COMPLETE:
                raise PublicationRefused("incomplete", status.value)        # rolls the whole unit back
            epoch = self._bump_epoch(c)
            c.execute("INSERT INTO revision_epochs VALUES (?, ?)", (revision, epoch))
            return self._receipt(c, ref, revision, sequence, sha, None if current is None else current[0],
                                 extraction, status, True, epoch)

    @staticmethod
    def epoch_of(c, revision: str) -> int:
        row = c.execute("SELECT epoch FROM revision_epochs WHERE revision_id = ?", (revision,)).fetchone()
        return 0 if row is None else row[0]       # 0: published by the legacy ``ingest`` path

    @staticmethod
    def _receipt(c, ref, revision, sequence, sha, previous, extraction, status, created, epoch) -> PublicationReceipt:
        pages = c.execute("SELECT page_count FROM extractions WHERE extraction_id=?", (extraction,)).fetchone()[0]
        kinds = tuple(sorted((k, n) for k, n in c.execute(
            "SELECT kind, COUNT(*) FROM items WHERE extraction_id=? GROUP BY kind", (extraction,))))
        return PublicationReceipt(ref.tenant, ref.source_instance, ref.document_id, revision, sequence, sha, previous,
                                  extraction, status, pages, kinds, epoch, created)

    def withdraw_revision(self, ref: DocumentRef, *, expected_revision: str) -> int:
        """Withdraw the document only if ``expected_revision`` is still current (compare-and-swap); returns the
        store epoch of the withdrawal. A concurrent replacement makes this ``stale_prior``."""
        with self._write() as c:
            current = c.execute("SELECT revision_id FROM revisions WHERE tenant=? AND source_instance=? AND "
                                "document_id=? AND state='current'",
                                (ref.tenant, ref.source_instance, ref.document_id)).fetchone()
            if current is None or current[0] != expected_revision:
                raise PublicationRefused("stale_prior")
            c.execute("UPDATE documents SET state='withdrawn' WHERE tenant=? AND source_instance=? AND document_id=?",
                      (ref.tenant, ref.source_instance, ref.document_id))
            c.execute("UPDATE revisions SET state='withdrawn' WHERE revision_id=?", (expected_revision,))
            return self._bump_epoch(c)

    def reprocess(self, ref: DocumentRef, revision_id: str) -> IngestResult:
        """Run the current extractor on a stored revision; idempotent for an extractor that already ran."""
        extractor = pdf.extractor_identity(self.limits)
        with self._write() as c:
            row = c.execute("SELECT r.sequence, r.sha256, b.bytes FROM revisions r JOIN blobs b ON "
                            "b.tenant=r.tenant AND b.sha256=r.sha256 WHERE r.revision_id=? AND r.tenant=? AND "
                            "r.source_instance=? AND r.document_id=?",
                            (revision_id, ref.tenant, ref.source_instance, ref.document_id)).fetchone()
            if row is None:
                raise KeyError(revision_id)
            created, extraction, status, failures = self._extract(c, ref.tenant, revision_id, row[2], extractor)
        return IngestResult(revision_id, row[0], row[1], extraction, status, False, created, (), failures)

    def _extract(self, c, tenant: str, revision: str, data: bytes, extractor: ExtractorIdentity):
        extraction = extraction_id(revision, extractor)
        existing = c.execute("SELECT status FROM extractions WHERE extraction_id=?", (extraction,)).fetchone()
        if existing is not None:
            failures = tuple(ContentFailure(p, code, detail) for p, code, detail in c.execute(
                "SELECT page, code, detail FROM failures WHERE extraction_id=? ORDER BY ordinal", (extraction,)))
            return False, extraction, ExtractionStatus(existing[0]), failures
        result = pdf.extract(data, extraction, self.limits)
        c.execute("INSERT INTO extractions VALUES (?,?,?,?,?)",
                  (extraction, revision, json.dumps(extractor.to_json(), sort_keys=True), result.status.value,
                   result.page_count))
        for i, failure in enumerate(result.failures):
            c.execute("INSERT INTO failures VALUES (?,?,?,?,?)", (extraction, i, failure.page, failure.code,
                                                                   failure.detail))
        for sha, blob in result.blobs.items():
            c.execute("INSERT OR IGNORE INTO blobs VALUES (?,?,?)", (tenant, sha, blob))
        for i, item in enumerate(result.items):
            c.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (item.locator, extraction, i, item.kind.value, item.page, json.dumps(list(item.path)),
                       item.parent, None if item.region is None else json.dumps(item.region.to_json(), sort_keys=True),
                       json.dumps(item.content, sort_keys=True), item.derivative_sha256, item.blob_sha256))
        return True, extraction, result.status, tuple(result.failures)

    def withdraw(self, ref: DocumentRef) -> None:
        """Withdraw a document: every revision and derivative becomes unavailable; bytes stay for audit."""
        with self._write() as c:
            updated = c.execute("UPDATE documents SET state='withdrawn' WHERE tenant=? AND source_instance=? AND "
                                "document_id=?", (ref.tenant, ref.source_instance, ref.document_id)).rowcount
            if updated != 1:
                raise KeyError(ref.document_id)
            c.execute("UPDATE revisions SET state='withdrawn' WHERE tenant=? AND source_instance=? AND "
                      "document_id=? AND state='current'", (ref.tenant, ref.source_instance, ref.document_id))

    # ----------------------------------------------------------------- authorized reads
    def _document(self, tenant, source_instance, document_id, revision_id):
        row = self.connection.execute(
            "SELECT d.state, d.canonical_key, r.sequence, r.sha256, r.state FROM documents d JOIN revisions r ON "
            "r.tenant=d.tenant AND r.source_instance=d.source_instance AND r.document_id=d.document_id "
            "WHERE d.tenant=? AND d.source_instance=? AND d.document_id=? AND r.revision_id=?",
            (tenant, source_instance, document_id, revision_id)).fetchone()
        if row is None:
            raise DocumentUnavailable("not_found")
        if row[0] != DocumentState.ACTIVE or row[4] == RevisionState.WITHDRAWN:
            raise DocumentUnavailable("withdrawn")
        if row[4] != RevisionState.CURRENT:
            raise DocumentUnavailable("stale_revision")
        return DocumentRef(tenant, source_instance, document_id, row[1]), row[2], row[3]

    @staticmethod
    def _allowed(authorizer: Authorizer, tenant: str, source_instance: str, resource: str) -> bool:
        try:
            return authorizer(tenant, source_instance, resource) is True
        except Exception:
            return False

    def _view(self, ref, sequence, revision_sha, revision_id, row, authorizer) -> EvidenceView:
        (locator, extraction, kind, page, path, parent, region, content, derivative_sha, blob_sha,
         extractor_json, status) = row
        binding = AuthorizationBinding(ref.tenant, ref.source_instance, ref.parent_resource,
                                       f"{ref.parent_resource}#{locator}")
        if not self._allowed(authorizer, ref.tenant, ref.source_instance, binding.parent_resource):
            raise DocumentUnavailable("parent_unauthorized")
        if not self._allowed(authorizer, ref.tenant, ref.source_instance, binding.derivative_resource):
            raise DocumentUnavailable("derivative_unauthorized")
        kind = EvidenceKind(kind)
        content = json.loads(content)
        blob = None
        if blob_sha is not None:
            found = self.connection.execute("SELECT bytes FROM blobs WHERE tenant=? AND sha256=?",
                                            (ref.tenant, blob_sha)).fetchone()
            if found is None or hashlib.sha256(found[0]).hexdigest() != blob_sha:
                raise DocumentUnavailable("provenance_mismatch")
            blob = bytes(found[0])
        if hashlib.sha256(derivative_bytes(kind, content, blob)).hexdigest() != derivative_sha:
            raise DocumentUnavailable("provenance_mismatch")
        extractor = json.loads(extractor_json)
        identity = ExtractorIdentity(extractor["name"], extractor["version"],
                                     tuple(sorted(extractor["libraries"].items())),
                                     tuple(sorted(extractor["settings"].items())))
        if identity.digest != extractor["digest"]:
            raise DocumentUnavailable("provenance_mismatch")
        region = None if region is None else Region(**{k: v for k, v in json.loads(region).items()
                                                       if k not in ("coordinates", "unit")})
        item = EvidenceItem(locator, kind, page, tuple(json.loads(path)), parent, region, content, derivative_sha,
                            blob_sha)
        return EvidenceView(INTERFACE_VERSION, ref, revision_id, revision_sha, sequence, RevisionState.CURRENT,
                            extraction, identity, ExtractionStatus(status), item, binding, INTERFACE_VERSION, blob)

    _ITEM = ("SELECT i.locator, i.extraction_id, i.kind, i.page, i.path, i.parent, i.region, i.content, "
             "i.derivative_sha256, i.blob_sha256, e.extractor, e.status FROM items i JOIN extractions e ON "
             "e.extraction_id=i.extraction_id WHERE e.revision_id=? ")

    def read(self, request: EvidenceRequest, authorizer: Authorizer) -> EvidenceView:
        """One evidence item of the current revision, if the parent and the derivative are both authorized."""
        ref, sequence, sha = self._document(request.tenant, request.source_instance, request.document_id,
                                            request.revision_id)
        row = self.connection.execute(self._ITEM + "AND i.locator=?", (request.revision_id, request.locator)
                                      ).fetchone()
        if row is None:
            raise DocumentUnavailable("locator_not_in_revision")
        return self._view(ref, sequence, sha, request.revision_id, row, authorizer)

    def evidence(self, tenant: str, source_instance: str, document_id: str, revision_id: str,
                 authorizer: Authorizer, kinds: frozenset[EvidenceKind] | None = None) -> list[EvidenceView]:
        """Retrieval listing: only items whose derivative is authorized; parent refusal refuses everything."""
        ref, sequence, sha = self._document(tenant, source_instance, document_id, revision_id)
        if not self._allowed(authorizer, tenant, source_instance, ref.parent_resource):
            raise DocumentUnavailable("parent_unauthorized")
        views = []
        for row in self.connection.execute(self._ITEM + "ORDER BY i.extraction_id, i.ordinal", (revision_id,)):
            if kinds is not None and EvidenceKind(row[2]) not in kinds:
                continue
            try:
                views.append(self._view(ref, sequence, sha, revision_id, row, authorizer))
            except DocumentUnavailable as refusal:
                if refusal.reason != "derivative_unauthorized":
                    raise
        return views

    def original(self, tenant: str, source_instance: str, document_id: str, revision_id: str,
                 authorizer: Authorizer) -> bytes:
        """The preserved original bytes of the current revision (parent authorization; integrity checked)."""
        ref, _, sha = self._document(tenant, source_instance, document_id, revision_id)
        if not self._allowed(authorizer, tenant, source_instance, ref.parent_resource):
            raise DocumentUnavailable("parent_unauthorized")
        row = self.connection.execute("SELECT bytes FROM blobs WHERE tenant=? AND sha256=?", (tenant, sha)
                                      ).fetchone()
        if row is None or hashlib.sha256(row[0]).hexdigest() != sha:
            raise DocumentUnavailable("provenance_mismatch")
        return bytes(row[0])

    def current_revision(self, tenant: str, source_instance: str, document_id: str,
                         authorizer: Authorizer) -> str:
        if not self._allowed(authorizer, tenant, source_instance,
                             DocumentRef(tenant, source_instance, document_id).parent_resource):
            raise DocumentUnavailable("parent_unauthorized")
        row = self.connection.execute(
            "SELECT r.revision_id FROM revisions r JOIN documents d ON r.tenant=d.tenant AND "
            "r.source_instance=d.source_instance AND r.document_id=d.document_id WHERE d.state='active' AND "
            "r.state='current' AND d.tenant=? AND d.source_instance=? AND d.document_id=?",
            (tenant, source_instance, document_id)).fetchone()
        if row is None:
            raise DocumentUnavailable("not_found")
        return row[0]

    def extraction(self, extraction: str) -> tuple[ExtractionStatus, int, tuple[ContentFailure, ...]]:
        """Pipeline status of an extraction (not a principal-facing read)."""
        row = self.connection.execute("SELECT status, page_count FROM extractions WHERE extraction_id=?",
                                      (extraction,)).fetchone()
        if row is None:
            raise KeyError(extraction)
        failures = tuple(ContentFailure(p, code, detail) for p, code, detail in self.connection.execute(
            "SELECT page, code, detail FROM failures WHERE extraction_id=? ORDER BY ordinal", (extraction,)))
        return ExtractionStatus(row[0]), row[1], failures
