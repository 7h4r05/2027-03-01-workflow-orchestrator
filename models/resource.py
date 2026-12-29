from dataclasses import dataclass


@dataclass
class Resource:
    address: str
    type: str
    body: str
    attributes: list[str]
    referenced_by: list[str]
