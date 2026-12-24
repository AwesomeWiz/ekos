"""Placement over pinned R4 configurations. No arbitrary payload or network worker."""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from uuid import UUID

from model_runtime.contracts import Cancellation, ModelConfig, ModelId, Operation
from multimodal_intelligence.runtime import Endpoint


@dataclass(frozen=True)
class Worker:
    name: str
    endpoint: Endpoint
    config: ModelConfig
    hardware: str
    quantization: str
    free_mb: int
    load: int
    resident: bool
    healthy: bool
    expires: float
    inference_ms: int
    queue_ms: int
    network_ms: int
    load_ms: int
    admitted: frozenset[Operation]

    @property
    def cost(self):
        return self.queue_ms+self.network_ms+self.inference_ms+(0 if self.resident else self.load_ms)


@dataclass(frozen=True)
class Job:
    nonce: UUID
    model: ModelId
    operation: Operation
    deadline: float
    cancel: Cancellation
    memory_mb: int
    tokens: int
    classification: str = "synthetic"
    provenance: str = "qualification-v1"
    release: str = "internal"
    schema: str = "test-word"


@dataclass(frozen=True)
class Receipt:
    nonce: UUID
    worker: str
    model: ModelId
    runtime: str
    schema: str
    outcome: str


class Placement:
    """Trusted operator pins bindings. Expiry and replay are local to one harness session."""
    def __init__(self, pins, clock=monotonic):
        self.pins=dict(pins)
        self.clock=clock
        self.lock=Lock()
        self.used=set()
        self.busy={}
        self.turn=0

    def candidates(self,job,workers,strategy="cost"):
        now=self.clock()
        if (job.cancel.cancelled or not isinstance(job.nonce,UUID) or not now<job.deadline<=now+60
                or (job.classification,job.provenance,job.release)!=("synthetic","qualification-v1","internal")
                or job.operation not in (Operation.TEXT,Operation.VISION)
                or job.schema!=("test-word" if job.operation==Operation.TEXT else "diagram-v1")
                or not 1<=job.memory_mb or not 1<=job.tokens):
            return []
        eligible=[]
        for w in workers:
            if (self.pins.get(w.name)!=(w.endpoint,w.config,w.hardware,w.quantization,w.admitted)
                    or w.healthy is not True or not now<w.expires<=now+300
                    or w.config.identity!=job.model or len(job.model.revision)!=64
                    or w.quantization not in w.config.quantizations
                    or job.operation not in w.config.operations & w.admitted
                    or job.tokens>w.config.context_tokens or job.memory_mb>w.free_mb
                    or not 0<=w.load+self.busy.get(w.name,0)<w.endpoint.concurrency
                    or any(type(v) is not int or v<0 for v in
                           (w.load,w.inference_ms,w.network_ms,w.load_ms,w.queue_ms))
                    or now+w.cost/1000>=job.deadline):
                continue
            eligible.append(w)
        if not eligible:
            return []
        if strategy=="round":
            i=self.turn%len(eligible)
            return eligible[i:]+eligible[:i]
        return sorted(eligible,key={"static":lambda w:0,"capability":lambda w:not w.resident,
                                    "load":lambda w:(w.load,w.queue_ms),"cost":lambda w:w.cost}[strategy])

    def run(self,job,workers,invoke,*,strategy="cost"):
        # Only synthetic doubles or the controlled loopback adapter may be injected.
        with self.lock:
            if len(self.used)>=4096 or job.nonce in self.used:
                raise PermissionError
            self.used.add(job.nonce)
            choices=self.candidates(job,workers,strategy)
            self.turn+=1
        for w in choices[:2]:
            with self.lock:
                if not self.candidates(job,[w]):
                    continue
                self.busy[w.name]=self.busy.get(w.name,0)+1
            try:
                receipt=invoke(w,job)
                if (type(receipt) is not Receipt or receipt!=Receipt(job.nonce,w.name,job.model,
                        w.endpoint.runtime_version,job.schema,"verified")):
                    raise PermissionError
                now=self.clock()
                if job.cancel.cancelled or now>=min(job.deadline,w.expires):
                    raise TimeoutError
                return receipt
            except ConnectionError:
                continue
            finally:
                with self.lock:
                    self.busy[w.name]-=1
        raise TimeoutError("no eligible worker")
