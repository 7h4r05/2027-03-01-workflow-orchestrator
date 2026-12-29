from dataclasses import dataclass
from typing import Literal, get_args

from models.audit_task import Area

Severity = Literal["critical", "high", "medium", "low"]
SEVERITIES: tuple[Severity, ...] = get_args(Severity)


@dataclass
class Finding:
    area: Area
    resource: str
    attribute: str
    issue: str
    severity: Severity
    recommendation: str
