"""Internal controlled language-to-fresh TIDE entry. No HTTP fallback."""

from dataclasses import dataclass

from intelligence.durable_fresh import FreshRequest, FreshStatus, PendingFresh
from intelligence.live_text import PlanOption, PlanStatus, select_plan
from model_runtime.contracts import Budget, Control
from model_runtime.live_local import QualifiedLocalText
from tide.issue_snapshot import MappingIdentity
from tide.model import SnapshotPoint
from tide.templates import BoundQuery

from services.fresh_query_service import FreshQueryService


@dataclass(frozen=True, slots=True)
class ExactIntent:
    option: PlanOption
    point: SnapshotPoint
    mapping: MappingIdentity | None = None

    def __post_init__(self):
        if not isinstance(self.option.target, BoundQuery):
            raise ValueError("Only typed exact queries are admitted")


class LiveExactService:
    def __init__(self, fresh: FreshQueryService, provider: QualifiedLocalText, intents: tuple[ExactIntent, ...]):
        self.fresh, self.provider, self.intents = fresh, provider, intents
        if not intents or len({item.option.target for item in intents}) != len(intents):
            raise ValueError("Expected uniquely mapped controlled intents")

    def prepare(self, db, credentials, question: str, request_id: str, *, cancel=None) -> PendingFresh:
        principal = self.fresh._principal(db, credentials)
        if principal is None or principal.tenant != self.fresh.fixture.catalog.tenant:
            return PendingFresh(FreshStatus.UNAVAILABLE)
        plan = select_plan(question, tuple(item.option for item in self.intents), self.provider,
                           Control(Budget(input_tokens=1800, output_tokens=32, timeout_ms=30_000, idle_ms=15_000),
                                   cancel),
                           admitted=lambda: self.fresh._principal(db, credentials) == principal)
        if plan.status is not PlanStatus.ACCEPTED:
            return PendingFresh(FreshStatus.UNAVAILABLE)
        selected = next(item for item in self.intents if item.option.target == plan.target)
        return self.fresh.prepare(db, credentials, FreshRequest(request_id, selected.option.target,
                                                                selected.point, selected.mapping))
