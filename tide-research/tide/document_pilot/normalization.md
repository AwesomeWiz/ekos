# Experimental extraction normalization

M1.1 normalization is deliberately narrow and page-local. It converts `CRLF` and
lone `CR` line endings to `LF`. It preserves all other Unicode code points, spaces,
tabs, punctuation, symbols, and page boundaries. It performs no NFC/NFD normalization,
whitespace folding, trimming, or punctuation cleanup. Text must be valid Unicode
encodable as strict UTF-8; lone surrogate code points are rejected.

All offsets are zero-based, half-open Python string character offsets (Unicode code
points), not UTF-8 byte offsets. Each normalized page retains its original extracted
text and a `PageOffsetMap`. The map contains one entry for every original boundary and
one reverse entry for every normalized boundary. A CRLF pair becomes one LF, so the
source boundary between CR and LF maps to a range covering the normalized newline.
Mapping a source span takes the lower bound at its start and upper bound at its end;
this is explicit and conservative when a span boundary falls inside a CRLF pair.
Mappings are page-scoped and never join adjacent pages.

The extraction output digest is an internal integrity check over typed output fields.
It is not a source identity, canonical key, wire format, or approved cross-component
serialization. Normalized output gets a new digest while retaining the source output
digest and original extraction for comparison.

## Parser adapters

`Extractor` accepts explicit bytes, media type, extractor identity, and version through
`ExtractionInput`. `Utf8TextExtractor` is tested for `text/plain`; a form-feed denotes
a page break and non-empty physical lines become ordered blocks and regions. The
marker-format adapter in `test_document_pilot.py` is fixture-only.

No PDF or DOCX parser package is declared or available in the current research Python
environment. The generic adapter seam can host PDF or DOCX implementations later, but
this pilot does not parse or claim support for either format. Parser adapters must
return validated page/block/region data, and normalization never runs a parser.
