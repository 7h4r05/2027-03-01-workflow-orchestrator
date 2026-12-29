from dataclasses import dataclass

from models.audit_task import Area


@dataclass
class Failure:
    area: Area
    error: str
