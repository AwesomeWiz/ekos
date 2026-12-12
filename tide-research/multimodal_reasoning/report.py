"""Provider-independent report and chart constraints over verified findings."""

from dataclasses import dataclass, field

from .contracts import ClaimState, Finding, Quantity, Response, Status


@dataclass(frozen=True)
class Section:
    heading: str
    findings: tuple[str, ...]


@dataclass(frozen=True)
class ReportTable:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]  # Cells are finding IDs, not generated values.


@dataclass(frozen=True)
class Point:
    label: str
    finding_id: str
    value: Quantity


@dataclass(frozen=True)
class Chart:
    chart_type: str
    unit: str
    points: tuple[Point, ...]


@dataclass(frozen=True)
class Report:
    title: str
    sections: tuple[Section, ...]
    tables: tuple[ReportTable, ...] = ()
    charts: tuple[Chart, ...] = ()
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValidatedReport:
    report: Report
    findings: tuple[Finding, ...] = field(repr=False)
    context: Response = field(repr=False)


def validate_report(report: Report, response: Response) -> ValidatedReport:
    """Bind all figures to cited calculated or directly supported values."""
    if (response.status not in {Status.SUPPORTED, Status.PARTIAL} or not report.title.strip()
            or not report.sections or len(report.sections) > 24 or len(report.tables) + len(report.charts) > 16):
        raise ValueError("Unsupported report contract.")
    available = {finding.claim_id: finding for finding in response.findings if
                 finding.state in {ClaimState.DIRECT, ClaimState.DERIVED} and finding.support and finding.value is not None}
    keys = set()
    for section in report.sections:
        if not section.heading.strip() or not section.findings:
            raise ValueError("Invalid report section.")
        keys.update(section.findings)
    for table in report.tables:
        if (not table.headers or any(not value.strip() for value in table.headers)
                or len(table.rows) > 256 or any(len(row) != len(table.headers) for row in table.rows)):
            raise ValueError("Invalid report table.")
        keys.update(key for row in table.rows for key in row)
    if keys - available.keys():
        raise ValueError("Unknown or unsupported report finding.")
    for chart in report.charts:
        if chart.chart_type not in {"bar", "line"} or not 0 < len(chart.points) <= 256:
            raise ValueError("Unsupported chart shape.")
        if len({point.label for point in chart.points}) != len(chart.points):
            raise ValueError("Duplicate chart label.")
        for point in chart.points:
            finding = available.get(point.finding_id)
            if (not point.label.strip() or not isinstance(point.value, Quantity) or finding is None
                    or not isinstance(finding.value, Quantity) or point.value != finding.value
                    or point.value.unit != chart.unit):
                raise ValueError("Chart value or unit lacks a verified finding.")
            keys.add(point.finding_id)
    return ValidatedReport(report, tuple(available[key] for key in sorted(keys)), response)
