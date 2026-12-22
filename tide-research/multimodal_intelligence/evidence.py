"""Consumer of Arnold's proposed document-evidence-v1 serialized view.

This is a provisional read boundary, not an extractor, ACL publisher or A1
bundle encoding. The trusted catalog pins the entire authorized record as well
as its deliverable bytes so model output cannot fabricate locator coordinates.
"""

from dataclasses import dataclass, field
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
from hashlib import sha256
import json
import re
from typing import Protocol
from urllib.parse import quote

from model_runtime.validation import strict_json
from multimodal_reasoning.contracts import Page
from tide.model import Principal, SourceReference, validate_identifier


VERSION = 'document-evidence-v1'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')


def digest(value):
    return sha256(canonical(value)).hexdigest()


def hex_digest(value):
    return isinstance(value, str) and re.fullmatch(r'[a-f0-9]{64}', value) is not None


@dataclass(frozen=True, slots=True)
class Reference:
    tenant: str = field(repr=False)
    source_instance: str = field(repr=False)
    document_id: str = field(repr=False)
    revision: str = field(repr=False)
    locator: str = field(repr=False)
    record_sha256: str = field(repr=False)
    projection: str = VERSION

    def __post_init__(self):
        for value in (self.tenant,self.source_instance,self.document_id,self.revision,self.locator,self.projection):
            validate_identifier(value)
        # The controlled consumer refuses unresolved encoded source-instance
        # translations. Native document resource naming remains Arnold's proposal.
        if quote(self.source_instance,safe='') != self.source_instance:
            raise ValueError('Ambiguous source-instance mapping')
        if (not re.fullmatch(r'rev-[a-f0-9]{32}', self.revision)
                or not re.fullmatch(r'loc-[a-f0-9]{32}', self.locator)
                or not hex_digest(self.record_sha256) or self.projection != VERSION):
            raise ValueError('Malformed pinned evidence identity')

    @property
    def parent(self):
        return f'document:{quote(self.source_instance, safe="")}:{quote(self.document_id, safe="")}'

    @property
    def resource(self):
        return self.parent + '#' + self.locator

    @property
    def source(self):
        return SourceReference(self.resource, self.revision, self.resource)


@dataclass(frozen=True, slots=True)
class View:
    record: bytes = field(repr=False)
    payload: bytes = field(repr=False)


class Reader(Protocol):
    """Trusted reader supplied by the host. Both parent and derivative checks
    and current revision/withdrawal checks must be applied on every read."""

    def allows(self, principal: Principal, source_instance: str, resource: str) -> bool: ...
    def read(self, principal: Principal, reference: Reference) -> View: ...


@dataclass(frozen=True, slots=True)
class Record:
    reference: Reference
    kind: str
    page: Page
    path: tuple
    content: bytes = field(repr=False)
    payload: bytes = field(repr=False)
    extractor: str
    derivative_sha256: str

    def metadata(self):
        return strict_json(self.content)


def decode(ref: Reference, view: View) -> Record:
    """Check exact record provenance against the host-owned immutable reference."""
    if (not isinstance(view.record, bytes) or not isinstance(view.payload, bytes)
            or len(view.record) > 256_000 or len(view.payload) > 4_000_000
            or not hex_digest(ref.record_sha256) or sha256(view.record).hexdigest() != ref.record_sha256):
        raise ValueError('Unbound evidence record')
    data = strict_json(view.record)
    doc, rev, ext, item = (data[key] for key in ('document', 'revision', 'extraction', 'evidence'))
    auth = data['authorization']
    identity = (ref.tenant, ref.source_instance, ref.document_id)
    if (tuple(doc[key] for key in ('tenant', 'source_instance', 'document_id')) != identity
            or doc['parent_resource'] != ref.parent or rev['revision_id'] != ref.revision
            or doc.get('canonical_key') is not None
            or item['locator'] != ref.locator or data['interface_version'] != VERSION
            or data['projection_version'] != ref.projection or ref.projection != VERSION
            or data['lifecycle'] != {'document': 'active', 'revision': 'current'} or rev['state'] != 'current'
            or ext['status'] not in {'complete', 'partial'}
            or auth != {'tenant': ref.tenant, 'source_instance': ref.source_instance,
                        'parent_resource': ref.parent, 'derivative_resource': ref.resource}
            or type(rev['sequence']) is not int or rev['sequence'] < 1 or not hex_digest(rev['sha256'])):
        raise ValueError('Invalid evidence binding')
    if ref.revision != 'rev-' + digest([VERSION, *identity, rev['sequence'], rev['sha256']])[:32]:
        raise ValueError('Invalid revision identity')
    extractor = ext['extractor']
    for value in (extractor['name'], extractor['version']):
        validate_identifier(value)
    if any(not isinstance(extractor[key], dict) or any(type(name) is not str or type(value) is not str
                                                       for name,value in extractor[key].items())
           for key in ('libraries','settings')):
        raise ValueError('Invalid extractor identity')
    expected = digest([extractor['name'], extractor['version'], sorted([list(p) for p in extractor['libraries'].items()]),
                       sorted([list(p) for p in extractor['settings'].items()])])
    if extractor['digest'] != expected or ext['extraction_id'] != 'ext-' + digest([VERSION, ref.revision, expected])[:32]:
        raise ValueError('Invalid extraction identity')
    kind, path, region = item['kind'], item['path'], item['region']
    shapes = {'page': (), 'text_block': ('text', int), 'table': ('table', int),
              'table_cell': ('table', int, 'cell', int, int), 'image': ('image', int),
              'drawing_region': ('drawing', int)}
    shape = shapes.get(kind)
    if (shape is None or type(path) is not list or len(path)<2 or path[:2] != ['page', item['page']]
            or type(path[1]) is not int or type(item['page']) is not int or item['page'] < 1
            or len(path) != 2 + len(shape) or any((type(value) is not int or value < 0) if expected is int else value != expected
                                                  for value, expected in zip(path[2:], shape))
            or ref.locator != 'loc-' + digest([VERSION, ext['extraction_id'], kind, path])[:32]):
        raise ValueError('Invalid structural locator')
    parent_kind, parent_path = ('table', path[:4]) if kind == 'table_cell' else ('page', path[:2])
    parent = None if kind == 'page' else 'loc-' + digest([VERSION, ext['extraction_id'], parent_kind, parent_path])[:32]
    if item['parent'] != parent:
        raise ValueError('Invalid structural parent')
    if (region['coordinates'] != 'pdf-points-top-left' or region['unit'] != 'centipoint'
            or type(region['page']) is not int or region['page'] != item['page']):
        raise ValueError('Invalid coordinate basis')
    left, top, right, bottom, width, height = (region[k] for k in ('x0', 'top', 'x1', 'bottom', 'page_width', 'page_height'))
    if (any(type(n) is not int for n in (left, top, right, bottom, width, height))
            or not 0 <= left < right <= width or not 0 <= top < bottom <= height):
        raise ValueError('Invalid image region')
    with localcontext() as context:
        context.prec = 28
        context.rounding = ROUND_HALF_EVEN
        box = tuple((Decimal(n) / Decimal(d)).quantize(Decimal('0.000001')) for n,d in
                    ((left,width),(top,height),(right,width),(bottom,height)))
    if box[0]>=box[2] or box[1]>=box[3]:
        raise ValueError('Degenerate normalized region')
    page = Page(region['page'], box=box)
    content = item['content']
    if type(content) is not dict:
        raise ValueError('Invalid evidence content')
    if kind == 'table_cell' and (type(content.get('row')) is not int or type(content.get('column')) is not int
                                 or (content['row'],content['column']) != tuple(path[-2:])):
        raise ValueError('Cell coordinates disagree with locator')
    if kind in {'text_block','table_cell'} and type(content.get('text')) is not str:
        raise ValueError('Invalid text content')
    if kind == 'image':
        if (content.get('format') != 'png' or any(type(content.get(key)) is not int or not 1 <= content[key] <= 2048
                                                  for key in ('pixel_width','pixel_height'))):
            raise ValueError('Unsupported image metadata')
        expected_bytes = view.payload
        if item['blob_sha256'] != sha256(view.payload).hexdigest():
            raise ValueError('Invalid image blob')
    else:
        expected_bytes = content['text'].encode('utf-8') if kind in {'text_block', 'table_cell'} else canonical({'kind': kind, 'content': content})
        if item['blob_sha256'] is not None:
            raise ValueError('Unexpected blob')
    if view.payload != expected_bytes or item['derivative_sha256'] != sha256(view.payload).hexdigest():
        raise ValueError('Derivative hash mismatch')
    return Record(ref, kind, page, tuple(path), canonical(content), view.payload, extractor['digest'], item['derivative_sha256'])


def authorized_read(reader: Reader, principal: Principal, ref: Reference) -> Record:
    if principal.tenant != ref.tenant:
        raise ValueError('Evidence unavailable')
    try:
        if any(reader.allows(principal, ref.source_instance, resource) is not True for resource in (ref.parent, ref.resource)):
            raise ValueError('Evidence unavailable')
        record = decode(ref, reader.read(principal, ref))
        if any(reader.allows(principal, ref.source_instance, resource) is not True for resource in (ref.parent, ref.resource)):
            raise ValueError('Evidence unavailable')
        return record
    except Exception:
        raise ValueError('Evidence unavailable') from None


def authorized_records(reader: Reader, principal: Principal, refs, *, checkpoint=lambda: None):
    """Read a bounded set and recheck all grants after the last acquisition.

    This catches a revocation detected during another read. The caller still
    needs an atomic authority contract for concurrent production delivery.
    """
    records = []
    size = 0
    for ref in refs:
        checkpoint()
        record = authorized_read(reader, principal, ref)
        size += len(record.payload)
        if size > 8_000_000:
            raise ValueError('Evidence exceeds controlled materialization limit')
        records.append(record)
    for ref in refs:
        checkpoint()
        try:
            if principal.tenant != ref.tenant or any(reader.allows(principal, ref.source_instance, resource) is not True
                                                     for resource in (ref.parent, ref.resource)):
                raise ValueError('Evidence unavailable')
        except Exception:
            raise ValueError('Evidence unavailable') from None
    checkpoint()
    return tuple(records)
