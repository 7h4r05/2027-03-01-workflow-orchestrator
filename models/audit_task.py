from dataclasses import dataclass
from typing import Literal, get_args

Area = Literal["network", "storage", "iam", "security", "cost"]
AREAS: tuple[Area, ...] = get_args(Area)


@dataclass
class AuditTask:
    area: Area
    resources: list[str]
    reason: str
