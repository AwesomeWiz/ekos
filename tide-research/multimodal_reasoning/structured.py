"""Bounded arithmetic and directed paths over producer-validated payloads."""

from collections import deque
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, DecimalException, localcontext
from operator import eq, ge, gt, le, lt

from .contracts import Artifact, Calculate, Cells, ColumnKind, CompareOp, Diagram, Locator, Path, Quantity, Table, TableOp, Trust


class Unverifiable(ValueError):
    """A typed calculation could not be certified within the selected view."""


@dataclass(frozen=True, slots=True)
class Computed:
    value: object
    locations: tuple[tuple[Artifact, Locator], ...]


_COMPARE = {CompareOp.EQ: eq, CompareOp.LT: lt, CompareOp.LE: le, CompareOp.GT: gt, CompareOp.GE: ge}


def bounded_number(value):
    if type(value) not in {int, Decimal}:
        return False
    if type(value) is int and value.bit_length() > 100:
        return False
    number = Decimal(value)
    return number.is_finite() and len(number.as_tuple().digits) <= 30 and abs(number.adjusted()) <= 100


def valid_cell(column, value) -> bool:
    if value is None:
        return True
    match column.kind:
        case ColumnKind.NUMBER:
            return bounded_number(value)
        case ColumnKind.TEXT:
            return type(value) is str and len(value) <= 4096
        case ColumnKind.BOOLEAN:
            return type(value) is bool
        case ColumnKind.DATE:
            return type(value) is date
    return False


def validate_table(table: Table) -> None:
    if (not table.sheet.strip() or not 0 < len(table.columns) <= 32 or len(table.rows) > 256
            or len({col.name for col in table.columns}) != len(table.columns)):
        raise Unverifiable("table_shape")
    for col in table.columns:
        if (not col.name.strip() or not isinstance(col.kind, ColumnKind)
                or (col.kind is ColumnKind.NUMBER and (not col.unit or not col.unit.strip()))
                or (col.kind is not ColumnKind.NUMBER and col.unit is not None)):
            raise Unverifiable("column_type")
    if (len({row.row_id for row in table.rows}) != len(table.rows)
            or len({row.source_row for row in table.rows}) != len(table.rows)):
        raise Unverifiable("ambiguous_row_identity")
    for row in table.rows:
        if (not row.row_id.strip() or type(row.source_row) is not int or row.source_row < 1
                or len(row.values) != len(table.columns)
                or any(not valid_cell(col, value) for col, value in zip(table.columns, row.values, strict=True))):
            raise Unverifiable("invalid_cell")


def calculate(artifact: Artifact, request: Calculate) -> Computed:
    table = artifact.payload
    if not isinstance(table, Table) or artifact.trust is Trust.PROVISIONAL or not table.complete:
        raise Unverifiable("uncertified_table")
    columns = {col.name: (index, col) for index, col in enumerate(table.columns)}
    if (request.column not in columns or len(request.filters) > 16
            or any(f.column not in columns or f.comparison not in _COMPARE for f in request.filters)):
        raise Unverifiable("unknown_column_or_filter")
    index, column = columns[request.column]
    filters = []
    touched = set()
    for condition in request.filters:
        filter_index, filter_column = columns[condition.column]
        value = condition.value
        if filter_column.kind is ColumnKind.NUMBER:
            if not isinstance(value, Quantity) or value.unit != filter_column.unit:
                raise Unverifiable("incompatible_units")
            value = value.value
        if value is None or not valid_cell(filter_column, value):
            raise Unverifiable("filter_type")
        filters.append((filter_index, condition.column, _COMPARE[condition.comparison], value))
    rows = []
    for row in sorted(table.rows, key=lambda r: r.source_row):
        matches = True
        for filter_index, name, operator, value in filters:
            current = row.values[filter_index]
            touched.add(Cells(table.sheet, row.source_row, name))
            if current is None:
                raise Unverifiable("missing_filter_cell")
            matches &= operator(current, value)
        if matches:
            rows.append(row)
    # Coverage and inclusion tests remain part of the provenance of aggregate results.
    touched.update(Cells(table.sheet, row.source_row, request.column) for row in rows)
    touched.add(Cells(table.sheet))
    operation = request.operation
    if operation is TableOp.COUNT:
        value = Quantity(Decimal(len(rows)), "count")
    elif operation is TableOp.FILTER:
        value = tuple(row.row_id for row in rows)
    else:
        values = [row.values[index] for row in rows]
        if not values or any(value is None for value in values):
            raise Unverifiable("missing_calculation_cell")
        if operation is TableOp.LOOKUP:
            if len(values) != 1:
                raise Unverifiable("ambiguous_lookup")
            value = Quantity(Decimal(values[0]), column.unit) if column.kind is ColumnKind.NUMBER else values[0]
        elif operation is TableOp.SORT:
            ranked = sorted(zip(rows, values), key=lambda item: item[1], reverse=request.descending)
            value = tuple(row.row_id for row, _ in ranked)
        elif operation is TableOp.COMPARE:
            if len(values) != 2:
                raise Unverifiable("comparison_requires_two_rows")
            value = "equal" if values[0] == values[1] else "greater" if values[0] > values[1] else "less"
        else:
            if column.kind is not ColumnKind.NUMBER:
                raise Unverifiable("numeric_column_required")
            with localcontext() as context:
                context.prec = 28
                context.rounding = "ROUND_HALF_EVEN"
                numbers = [Decimal(value) for value in values]
                try:
                    if operation is TableOp.PERCENT:
                        if request.denominator_column not in columns:
                            raise Unverifiable("percentage_denominator_required")
                        denominator_index, denominator = columns[request.denominator_column]
                        if denominator.kind is not ColumnKind.NUMBER or denominator.unit != column.unit:
                            raise Unverifiable("incompatible_units")
                        divisor = [row.values[denominator_index] for row in rows]
                        if any(amount is None for amount in divisor) or not sum(divisor):
                            raise Unverifiable("invalid_denominator")
                        touched.update(Cells(table.sheet, row.source_row, denominator.name) for row in rows)
                        value = Quantity(sum(numbers) * 100 / sum(divisor), "%")
                    else:
                        operation_fn = {
                            TableOp.SUM: sum, TableOp.AVERAGE: lambda items: sum(items) / len(items),
                            TableOp.MIN: min, TableOp.MAX: max,
                        }.get(operation)
                        if operation_fn is None:
                            raise Unverifiable("unsupported_table_operation")
                        value = Quantity(operation_fn(numbers), column.unit)
                except (DecimalException, ValueError) as error:
                    if isinstance(error, Unverifiable):
                        raise
                    raise Unverifiable("arithmetic_out_of_range") from None
    return Computed(value, tuple((artifact, loc) for loc in sorted(
        touched, key=lambda loc: (loc.sheet, loc.row or 0, loc.column or ""),
    )))


def diagram_path(artifacts: tuple[Artifact, ...], request: Path) -> Computed | None:
    if not 1 <= request.max_depth <= 8:
        raise Unverifiable("path_depth")
    diagrams = tuple(item for item in artifacts if isinstance(item.payload, Diagram) and item.trust is not Trust.PROVISIONAL)
    if len({item.base.point for item in diagrams}) > 1:
        raise Unverifiable("path_requires_matching_time")
    if request.end is None:
        locations = tuple((item, location) for item in diagrams for node, location in item.payload.nodes if node == request.start)
        return Computed(request.start.token, locations) if locations else None
    if request.start == request.end:
        return None  # A zero-hop identity is not a dependency edge.
    adjacency = {}
    for item in diagrams:
        for edge in item.payload.edges:
            if edge.explicit and edge.relation == request.relation:
                adjacency.setdefault(edge.start, []).append((edge.end, item, edge.locator))
    frontier = deque([(request.start, (request.start.token,), ())])
    visited = {request.start}
    while frontier:
        current, path, support = frontier.popleft()
        if len(support) >= request.max_depth:
            continue
        for target, artifact, locator in sorted(adjacency.get(current, ()), key=lambda v: (v[0].token, v[1].key, v[2])):
            extended = (*path, target.token)
            cites = (*support, (artifact, locator))
            if target == request.end:
                return Computed(extended, cites)
            if target not in visited:
                visited.add(target)
                frontier.append((target, extended, cites))
    return None
