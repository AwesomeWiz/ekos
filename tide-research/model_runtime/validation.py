"""Strict JSON and bounded inline RGB(A) PNG inputs for the experiment."""

import json
import struct
import zlib
from math import isfinite

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry

from tide.model import SourceReference

from .contracts import FailureCode, ImageInput, ImageKind, InferenceError, Schema


def strict_json(text: str | bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate member.")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("Invalid JSON constant.")

    def finite_float(value):
        parsed = float(value)
        if not isfinite(parsed):
            raise ValueError("JSON number overflow.")
        return parsed

    if isinstance(text, bytes):
        text = text.decode("utf-8")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid_constant, parse_float=finite_float)


def compile_schema(schema: Schema) -> Draft202012Validator:
    # The caller supplies a trusted schema. Runtime validation performs no reference retrieval.
    try:
        if not schema.identity or not isinstance(schema.document, dict):
            raise ValueError
        encoded = json.dumps(schema.document, allow_nan=False)
        if len(encoded.encode("utf-8")) > 16_384:
            raise ValueError
        document = strict_json(encoded)
        pending = [document]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                for key, value in item.items():
                    if key in {"$ref", "$dynamicRef"} and (not isinstance(value, str) or not value.startswith("#")):
                        raise ValueError
                    if key in {"$id", "$schema"}:
                        raise ValueError
                    pending.append(value)
            elif isinstance(item, list):
                pending.extend(item)
        Draft202012Validator.check_schema(document)
        return Draft202012Validator(document, registry=Registry())
    except (ValueError, TypeError, RecursionError, SchemaError):
        raise InferenceError(FailureCode.INVALID_INPUT) from None


def validated_output(text: str, validator: Draft202012Validator):
    try:
        parsed = strict_json(text)
        if not validator.is_valid(parsed):
            raise ValueError
        return parsed
    except Exception:
        raise InferenceError(FailureCode.INVALID_OUTPUT) from None


def validate_png(image: ImageInput, byte_limit: int) -> tuple[int, int]:
    """Check bounded, non-interlaced RGB/RGBA PNGs without resolving any locator."""
    invalid = FailureCode.INVALID_INPUT
    if (not isinstance(image, ImageInput) or not isinstance(image.png, bytes)
            or not isinstance(image.kind, ImageKind) or not isinstance(image.source, SourceReference)
            or not isinstance(image.locator, str) or not image.locator.strip() or len(image.locator) > 512):
        raise InferenceError(invalid)
    data = image.png
    if len(data) > min(byte_limit, 4_000_000):
        raise InferenceError(FailureCode.BUDGET)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise InferenceError(invalid)
    position = 8
    size = None
    compressed = bytearray()
    while position + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, position)
        end = position + length + 12
        if end > len(data):
            break
        body = data[position + 8:end - 4]
        (checksum,) = struct.unpack_from(">I", data, end - 4)
        if zlib.crc32(kind + body) != checksum:
            break
        if position == 8 and kind == b"IHDR" and length == 13:
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", body)
            if not (0 < width <= 2048 and 0 < height <= 2048 and depth == 8
                    and color in {2, 6} and compression == filtering == interlace == 0):
                break
            size = (width, height, width * (3 if color == 2 else 4) + 1)
        elif kind == b"IDAT" and size:
            compressed.extend(body)
        elif kind == b"IEND" and not length and end == len(data) and size and compressed:
            width, height, stride = size
            try:
                inflater = zlib.decompressobj()
                raw = inflater.decompress(compressed, height * stride + 1)
            except zlib.error:
                break
            if (inflater.eof and not inflater.unused_data and len(raw) == height * stride
                    and all(raw[index] <= 4 for index in range(0, len(raw), stride))):
                return width, height
            break
        else:
            break
        position = end
    raise InferenceError(invalid)
