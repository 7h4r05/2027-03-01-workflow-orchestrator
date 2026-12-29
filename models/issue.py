from dataclasses import dataclass
from models.audit_task import Area
from models.finding import Severity


@dataclass
class Issue:
    resource: str
    attribute: str
    severity: Severity
    issue: str
    recommendation: str
    severity_by_area: dict[Area, Severity]

    @property
    def has_conflict(self) -> bool:
        return len(set(self.severity_by_area.values())) > 1
