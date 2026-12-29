"""Controlled document extraction (Phase 2, M2): immutable revisions, typed evidence, authorized reads.

Optional dependency: requirements-extraction.txt. Interface: docs/document-evidence-interface-v1.md.
"""

from .model import (COORDINATES, INTERFACE_VERSION, AuthorizationBinding, ContentFailure, DocumentRef,
                    DocumentState, EvidenceItem, EvidenceKind, EvidenceView, ExtractionStatus, ExtractorIdentity,
                    Region, RevisionState)
from .store import (DocumentStore, DocumentUnavailable, DocumentWithdrawn, EvidenceRequest, IngestResult,
                    PublicationReceipt, PublicationRefused)

__all__ = ["COORDINATES", "INTERFACE_VERSION", "AuthorizationBinding", "ContentFailure", "DocumentRef",
           "DocumentState", "DocumentStore", "DocumentUnavailable", "DocumentWithdrawn", "EvidenceItem",
           "EvidenceKind", "EvidenceRequest", "EvidenceView", "ExtractionStatus", "ExtractorIdentity",
           "IngestResult", "PublicationReceipt", "PublicationRefused", "Region", "RevisionState"]
