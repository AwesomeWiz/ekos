"""Internal controlled pilot boundary. No URL, locator or client-supplied ACL is authoritative."""
from dataclasses import asdict, dataclass
import hashlib
import re

from .certified_acl import acquire, digest
from .guarded import _seal
from .model import validate_identifier
from .visibility import ReadUnavailable


@dataclass(frozen=True)
class Locator:
    tenant: str
    source: str
    revision: str
    extraction: str
    parent: str
    parent_sha256: str
    derivative: str
    derivative_sha256: str
    kind: str
    page: int
    coordinates: str
    region: tuple[int, int, int, int]
    offsets: tuple[int, int]

    def validate(self, pages, width, height, length):
        for field in (self.tenant, self.source, self.revision, self.extraction, self.parent, self.derivative):
            validate_identifier(field)
        if (self.kind not in ("page", "thumbnail", "text") or self.coordinates != "pixel-top-left"
                or self.parent == self.derivative or type(self.region) is not tuple or type(self.offsets) is not tuple
                or any(not re.fullmatch("[0-9a-f]{64}", h) for h in (self.parent_sha256, self.derivative_sha256))
                or any(type(n) is not int for n in (self.page, pages, width, height, length,
                                                   *self.region, *self.offsets))):
            raise ReadUnavailable
        x, y, right, bottom = self.region
        start, end = self.offsets
        if not (1 <= self.page <= pages and 0 <= x < right <= width and 0 <= y < bottom <= height
                and 0 <= start < end <= length):
            raise ReadUnavailable

    def domain(self):
        return "locator:" + digest(asdict(self))


def document(store, principal, scopes, requested, current, dimensions, content, request_id, *,
             original=False, byte_range=None):
    """Trusted catalog supplies current locator, dimensions and entire immutable representation.

    Ranges are half-open. The publisher must withdraw old locator domains on revision changes.
    """
    if (type(current) is not Locator or type(requested) is not Locator or current != requested
            or principal.tenant != current.tenant or type(original) is not bool or type(content) is not bytes):
        raise ReadUnavailable
    current.validate(*dimensions)
    with store.ledger.read_view(principal.tenant) as view:
        pin = acquire(view, principal, scopes, store._now())
    owners = [c for c in pin.acl.certificates if current.domain() in c.queries]
    resources = (current.parent, current.derivative)
    if (len(owners) != 1 or owners[0].source != current.source or pin.scopes != (owners[0].key,)
            or not set(resources).issubset(owners[0].resources)):
        raise ReadUnavailable
    pin.require(resources, store._now())
    expected = current.parent_sha256 if original else current.derivative_sha256
    if hashlib.sha256(content).hexdigest() != expected:
        raise ReadUnavailable
    if byte_range is not None:
        if (type(byte_range) is not tuple or len(byte_range) != 2 or any(type(n) is not int for n in byte_range)
                or not 0 <= byte_range[0] < byte_range[1] <= len(content)):
            raise ReadUnavailable
        content = content[slice(*byte_range)]
    proof = dict(locator=asdict(current), original=original, byte_range=byte_range)
    return _seal(store, pin, request_id, resources, content, proof, pin.certify(store._now()))
