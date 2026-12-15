"""Internal fixed-point integration. Only trusted synchronized authorities and controlled records."""
from dataclasses import dataclass, replace
import sqlite3
from time import monotonic

from adaptive_planner.contracts import Cost
from adaptive_planner.planner import Planner, Registry
from intelligence.entry import Exact, execute
from .graph import TemporalGraph
from .maintenance import Maintenance
from .model import ServiceOwnersQuery
from .r8 import PinnedExact, workflow_ports
from .resolver import EvidenceResolver, PinnedRead, required_resources
from .store import Fence, Ledger, LedgerError, ReadView, SqliteIssueSnapshotReader, SqliteSnapshotReader
from .visibility import ReadUnavailable


@dataclass(frozen=True)
class Session:
    ledger: Ledger
    stamp: Fence
    pin: PinnedRead
    views: tuple

    @classmethod
    def acquire(cls, ledger: Ledger, owner: EvidenceResolver, principal, point, queries, *, generation):
        """One coordinated snapshot replacement. Reject torn multi-template reads."""
        views = []
        stamp = None
        for query in queries:
            reader = SqliteSnapshotReader if isinstance(query, ServiceOwnersQuery) else SqliteIssueSnapshotReader
            view, current = reader(ledger).snapshot_and_fence(tenant=principal.tenant, query=query, point=point)
            if stamp is not None and (current != stamp or view.snapshot_id != views[0].snapshot_id):
                raise ReadUnavailable
            stamp = current
            views.append(view)
        if not views:
            raise ValueError("No certified reads requested")
        installed = owner.replace_snapshots(generation, tuple(views))
        pin = owner.pin(principal)
        if pin._generation != installed or pin.context.policy_epoch != stamp.policy_epoch:
            raise ReadUnavailable
        return cls(ledger, stamp, pin, tuple(views))

    def ports(self, task):
        if task.authority != self.pin.context or task.point != self.views[0].point:
            raise ReadUnavailable
        # A smaller task scope must never silently narrow a principal-wide exact count.
        for view in self.views:
            for fact in view.facts:
                required = required_resources(fact)
                if not required <= task.scope and self.pin.authorize(task.authority, required, frozenset()):
                    raise ReadUnavailable
        base = workflow_ports(self.pin, task)

        def current(active):
            return base.fence(active) and Maintenance(self.ledger).fence(self.stamp.tenant) == self.stamp

        return replace(base, fence=current)

    def bind(self, query):
        if query.authorization != self.pin.context or query.point != self.views[0].point:
            raise ReadUnavailable
        for view in self.views:
            if query.exact and query.exact.query == view.covered_query:
                # Only the physical checkpoint is assigned here. Retain the requested mapping.
                return replace(query, exact=replace(query.exact, snapshot_id=view.snapshot_id)), view
        raise ReadUnavailable

    def exact(self, task, lane):
        ports = self.ports(task)
        query, _ = self.bind(lane.query)
        if query.scope != task.scope:
            raise ReadUnavailable
        planner = Planner(Registry([PinnedExact(self.pin, Cost(8, 10))]), ports.policy)
        return Exact(replace(lane, query=query, planner=planner))

    def workflow_read(self, read):
        query, view = self.bind(read.query)

        def reader(request):
            if request != query:
                raise ReadUnavailable
            return view

        return replace(read, query=query, reader=reader)

    def graph(self, task):
        ports = self.ports(task)
        ports.check(task)
        graph = TemporalGraph.build(self.ledger, self.stamp.tenant, task.point, task.authority,
                                    lambda auth, res: ports.policy(auth, frozenset({res}), frozenset()))
        if graph.snapshot_id != self.views[0].snapshot_id:
            raise ReadUnavailable
        ports.check(task)
        return graph

    def seal(self, task):
        """Exclude SQLite writers while the resolver lock checks the pin. No network I/O."""
        try:
            with self.ledger._write() as conn:
                lineage = conn.execute("SELECT lineage_id FROM ledger_meta").fetchone()[0]
                current = ReadView(conn, self.stamp.tenant, lineage, 0).fence()
                return current == self.stamp and self.pin.fence(task)
        except (sqlite3.Error, LedgerError):
            return False

    def run(self, task, inputs, *, cancel=None):
        """Buffer the entire internal execution, including the report, until the joint check."""
        deadline = monotonic() + task.limits.wall_ms / 1000
        if isinstance(inputs, Exact):
            # Never execute a caller-supplied exact planner at this boundary.
            bound = inputs.read.query.exact
            inputs = self.exact(task, inputs.read)
            if inputs.read.query.exact != bound:
                raise ReadUnavailable
        result = execute(task, inputs, self.ports(task), cancel=cancel)
        if result.result.value is None or not self.seal(task):
            return None
        if monotonic() >= deadline or (cancel is not None and cancel.cancelled):
            return None
        return result
