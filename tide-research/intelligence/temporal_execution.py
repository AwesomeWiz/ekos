"""V3 fresh-only control plane. Never render or reseal a TIDE result here."""
from dataclasses import dataclass
from datetime import datetime
import re

from intelligence.durable_fresh import ControlledCatalog, FreshRequest, FreshStatus, PendingFresh, run_fresh
from intelligence.knowledge_plan import Op, Plan, compile_question
from tide.model import AuthorizationContext, SnapshotPoint
from tide.templates import BoundQuery, bind_query


@dataclass(frozen=True)
class FixturePartition:
    """Trusted publisher binding for one isolated AT01 ledger. Never infer from hits."""
    lineage: str
    head: int
    auth: AuthorizationContext
    query: BoundQuery
    catalog: ControlledCatalog


@dataclass(frozen=True)
class Historical:
    plan: Plan
    request: FreshRequest

    def prepare(self, store, recipient, catalog, admitted, *, partition=None):
        self.plan.validate(self.plan.authorization)
        if (self.plan.intent != Op.TEMPORAL or recipient != self.plan.authorization.principal
                or not isinstance(partition, FixturePartition) or partition.catalog != catalog
                or partition.auth != self.plan.authorization or partition.query != self.request.query
                or catalog.scopes != (("fixture","all"),) or not catalog.source_versions):
            return PendingFresh(FreshStatus.UNAVAILABLE)
        def current(user):
            return (recipient == user and admitted(user) is True
                    and partition.lineage == store.ledger.lineage_id
                    and partition.head == store.ledger.head())
        return run_fresh(store, recipient, self.request, catalog, admitted=current)


def historical(question, auth, mapping=None):
    """Bind explicit VT and TT only. Preserve the case of canonical identifiers."""
    plan = compile_question(question, auth)
    if plan.intent != Op.TEMPORAL:
        raise ValueError("missing temporal constraint")
    match = re.fullmatch(r"(.+?) as of (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z) at epoch (\d{1,18})\??",
                         question.strip())
    if match:
        point = SnapshotPoint(datetime.fromisoformat(match[2]),int(match[3]))
        for prefix, template, field in (
            ("who owned service ", "service_owners", "service_id"),
            ("list open high priority issues for ", "open_high_priority", "project_id"),
            ("count open high priority issues for ", "count_open_high_priority", "project_id"),
            ("who resolved issue ", "issue_resolvers", "issue_id"),
        ):
            if match[1].lower().startswith(prefix):
                value = match[1][len(prefix):]
                query = bind_query(dict(template=template,template_version=1,params={field:value}))
                return Historical(plan, FreshRequest(plan.identifier,query,point,mapping))
    raise ValueError("unsupported historical request")
