from collections import defaultdict
from models.finding import Finding, SEVERITIES, Severity
from models.issue import Issue
from models.audit_task import Area


class Aggregator:
    def aggregate(self, findings: list[Finding]) -> list[Issue]:
        grouped: dict[tuple[str, str], list[Finding]] = defaultdict(list)
        issues = []
        for finding in findings:
            grouped[(finding.resource, finding.attribute)].append(finding)

        for (resource, attribute), group in grouped.items():
            group.sort(key=lambda f: SEVERITIES.index(f.severity))
            worst = group[0]
            severity_by_area: dict[Area, Severity] = {}
            for finding in group:
                severity_by_area.setdefault(finding.area, finding.severity)

            issues.append(
                Issue(
                    resource=resource,
                    attribute=attribute,
                    severity=worst.severity,
                    issue=worst.issue,
                    recommendation=worst.recommendation,
                    severity_by_area=severity_by_area,
                )
            )
        return sorted(
            issues,
            key=lambda i: (SEVERITIES.index(i.severity), i.resource, i.attribute),
        )
