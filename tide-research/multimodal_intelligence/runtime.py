"""Bounded Ollama qualification using the existing R4 wire and validation logic.

Network-capable adapters are reserved for the synthetic qualification harness.
The application integration accepts fixture providers only until node admission
and enterprise dispatch contracts have been approved.
"""

from dataclasses import dataclass, field, replace
from copy import deepcopy
import json
import re
import ssl
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import httpx

from model_runtime.contracts import Control, Device, Failure, FailureCode, GenerationRequest, InferenceError, ModelConfig, Operation
from model_runtime.providers.ollama import OllamaAdapter


@dataclass(frozen=True, slots=True)
class Endpoint:
    url: str = field(repr=False)
    runtime_version: str
    concurrency: int = 1
    gpu_layers: int = 0

    def __post_init__(self):
        if not isinstance(self.url, str) or not re.fullmatch(r'https?://(?:[A-Za-z0-9.-]+|\[::1\]):[0-9]{1,5}/?', self.url):
            raise ValueError('Invalid inference endpoint')
        url = urlsplit(self.url)
        if url.hostname != '::1' and any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                                         for label in url.hostname.split('.')):
            raise ValueError('Invalid inference host')
        if (url.scheme not in {'http', 'https'} or not url.hostname or url.username is not None
                or url.password is not None or url.path not in {'', '/'} or url.query or url.fragment
                or url.port is None or not 1 <= url.port <= 65535
                or (not self.loopback and url.scheme != 'https')
                or not re.fullmatch(r'[A-Za-z0-9.-]+|::1', url.hostname)
                or not re.fullmatch(r'[A-Za-z0-9.\-+]{1,48}', self.runtime_version)
                or type(self.concurrency) is not int or not 1 <= self.concurrency <= 4
                or type(self.gpu_layers) is not int or not 0 <= self.gpu_layers <= 99):
            raise ValueError('Invalid inference endpoint')

    @property
    def loopback(self):
        return urlsplit(self.url).hostname in {'127.0.0.1', '::1'}


@dataclass(frozen=True, slots=True)
class Endpoints:
    """Operator-owned configuration. Unconfigured lanes are unavailable."""

    text: Endpoint | None = None
    vision: Endpoint | None = None
    embedding: Endpoint | None = None
    ocr: Endpoint | None = None


class QualificationControl(Control):
    """Per-request aggregate wire bytes, excluding discovery requests."""

    def __init__(self, budget, cancel=None, **options):
        super().__init__(budget, cancel, **options)
        self.chat_payload_bytes = 0


class QualificationAdapter(OllamaAdapter):
    """Synthetic-only qualification transport, never an enterprise provider.

    Remote TLS identity is checked by the caller-supplied private CA context.
    No redirects, environment proxies, arbitrary request URLs or cloud tags.
    A network caller must explicitly authorize the endpoint out of band.
    """

    def __init__(self, config: ModelConfig, endpoint: Endpoint, *, allowlist: frozenset[str],
                 tls: ssl.SSLContext | None = None, transport=None, authorized_synthetic=False):
        if (endpoint.url not in allowlist or not re.fullmatch(r'[a-f0-9]{64}', config.identity.revision)
                or not config.local or Device.CPU not in config.devices
                or not config.operations <= {Operation.TEXT, Operation.CHAT, Operation.STRUCTURED, Operation.VISION}
                or (transport is not None and type(transport) is not httpx.MockTransport)
                or (transport is None and authorized_synthetic is not True)
                or (transport is None and not endpoint.loopback and
                    (not isinstance(tls, ssl.SSLContext) or tls.verify_mode != ssl.CERT_REQUIRED or not tls.check_hostname))):
            raise ValueError('Unapproved synthetic qualification configuration')
        super().__init__(config, 'http://127.0.0.1:1', offline_attested=True)
        self.client.close()
        self.client = httpx.Client(base_url=endpoint.url, trust_env=False, follow_redirects=False,
                                   headers={'Accept-Encoding': 'identity'}, transport=transport,
                                   verify=tls if tls is not None else True,
                                   limits=httpx.Limits(max_connections=endpoint.concurrency,
                                                       max_keepalive_connections=endpoint.concurrency))
        self.endpoint = endpoint
        self.slots = BoundedSemaphore(endpoint.concurrency)
        self.mock_only = transport is not None
        # The real network transport is scoped to the original procedural
        # corpus. No caller-configured request, image or prompt may widen it.
        self.synthetic_requests = () if self.mock_only else self._corpus_requests()

    def _corpus_requests(self):
        from benchmarks.multimodal.corpus import CASES, render
        from model_runtime.contracts import ImageInput, ImageKind
        from tide.model import SourceReference
        from .visual import request_for

        requests = [GenerationRequest.text('Return exactly the word TEST.', 16, keep_alive=keep_alive)
                    for keep_alive in ('0', '5m')]
        if Operation.VISION in self.config.operations:
            for case in CASES:
                png, _, _ = render(case)
                image = ImageInput(png, ImageKind.IMAGE, SourceReference(case.name, 'synthetic-v1', case.name), case.name)
                requests.append(request_for(image))
        return tuple(deepcopy(requests))

    def probe(self, control):
        result = super().probe(control)
        if not result.failure and result.runtime_version != self.endpoint.runtime_version:
            return replace(result, failure=FailureCode.MISCONFIGURED)
        return result

    def _attempt(self, payload, control, wire_stream):
        body = json.loads(payload)
        body['options']['num_gpu'] = self.endpoint.gpu_layers
        body['options']['num_thread'] = 2
        body['think'] = False
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
        if len(encoded) > control.budget.input_bytes:
            raise InferenceError(FailureCode.BUDGET)
        if isinstance(control, QualificationControl):
            control.chat_payload_bytes += len(encoded)
        yield from super()._attempt(encoded, control, wire_stream)

    def generate(self, request, control: Control):
        if type(request) is not GenerationRequest or (not self.mock_only and request not in self.synthetic_requests):
            return Failure(FailureCode.INVALID_INPUT)
        if not self.slots.acquire(blocking=False):
            return Failure(FailureCode.BUDGET)
        try:
            result = super().generate(request, control)
            if isinstance(result, Failure):
                return result
            probe = self.probe(control)
            if probe.failure or probe.identity != result.model:
                return Failure(probe.failure or FailureCode.MISCONFIGURED)
            needed = {request.operation}
            if request.schema is not None:
                needed.add(Operation.STRUCTURED)
            if any(message.images for message in request.messages):
                needed.add(Operation.VISION)
            if not needed <= probe.advertised:
                return Failure(FailureCode.UNSUPPORTED)
            if (self.config.quantizations and probe.quantization not in self.config.quantizations):
                return Failure(FailureCode.MISCONFIGURED)
            control.remaining()
            return result
        except InferenceError as error:
            return Failure(error.code)
        finally:
            self.slots.release()

    def stream(self, request, control):
        # Network streaming is deliberately gated pending recipient/revocation contracts.
        from model_runtime.contracts import Failed
        yield Failed(Failure(FailureCode.UNSUPPORTED))
