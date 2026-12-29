"""Reads Terraform files and cuts them into resources.

This is not an HCL parser. It relies on the layout produced by `terraform fmt`:
top-level blocks start and end in the first column, and nested content is
indented by two spaces per level.
"""

import re
from pathlib import Path

from models.resource import Resource

# An attribute name for findings about the resource as a whole.
WHOLE_RESOURCE = "resource"

RESOURCE_HEADER = re.compile(r'^\s*resource\s+"', re.MULTILINE)
RESOURCE_BLOCK = re.compile(
    r'^resource "([\w-]+)" "([\w-]+)" \{\n(.*?)^\}', re.MULTILINE | re.DOTALL
)
LOCALS_BLOCK = re.compile(r"^locals \{\n.*?^\}", re.MULTILINE | re.DOTALL)
ATTRIBUTE = re.compile(r"^  ([\w-]+)\s*=", re.MULTILINE)
NESTED_BLOCK = re.compile(r"^  ([\w-]+) \{\n(.*?)^  \}", re.MULTILINE | re.DOTALL)
NESTED_ATTRIBUTE = re.compile(r"^    ([\w-]+)\s*=", re.MULTILINE)
NESTED_NAME = re.compile(r'^    name\s*=\s*"([^"]+)"', re.MULTILINE)


def load_resources(path: str | Path) -> dict[str, Resource]:
    source = _read_source(path)
    resources = {}
    for match in RESOURCE_BLOCK.finditer(source):
        resource_type, name, content = match.groups()
        address = f"{resource_type}.{name}"
        resources[address] = Resource(
            address=address,
            type=resource_type,
            body=match.group(0),
            attributes=_find_attributes(content),
            referenced_by=[],
        )

    # A resource skipped here would silently disappear from the audit.
    expected = len(RESOURCE_HEADER.findall(source))
    if len(resources) != expected:
        raise ValueError(
            f"Read {len(resources)} of {expected} resources in {path}. "
            "Run `terraform fmt` on the files first."
        )

    for resource in resources.values():
        resource.referenced_by = _find_references(resource.address, resources)
    return resources


def load_locals(path: str | Path) -> str:
    return "\n\n".join(LOCALS_BLOCK.findall(_read_source(path)))


def render_slice(
    resources: dict[str, Resource], addresses: list[str], locals_block: str = ""
) -> str:
    """Returns the Terraform code for one worker: only the given resources.

    A worker cannot see who uses a resource outside its slice, so the references
    found in the whole configuration are added as a comment.
    """
    parts = [locals_block] if locals_block else []
    for address in addresses:
        resource = resources[address]
        references = ", ".join(resource.referenced_by) or "nothing"
        parts.append(f"# referenced by: {references}\n{resource.body}")
    return "\n\n".join(parts)


def _read_source(path: str | Path) -> str:
    # Only *.tf: expected.json has the answers and must never reach the model.
    files = sorted(Path(path).glob("*.tf"))
    if not files:
        raise ValueError(f"No .tf files found in {path}.")
    return "\n".join(file.read_text(encoding="utf-8") for file in files)


def _find_attributes(content: str) -> list[str]:
    """Lists the names that a finding can point to as the cause."""
    attributes = [WHOLE_RESOURCE, *ATTRIBUTE.findall(content)]
    for block, block_content in NESTED_BLOCK.findall(content):
        name = NESTED_NAME.search(block_content)
        if name:
            # A named block, such as security_rule, can appear many times.
            attributes.append(f"{block}.{name.group(1)}")
        else:
            attributes += [
                f"{block}.{attribute}"
                for attribute in NESTED_ATTRIBUTE.findall(block_content)
            ]
    return list(dict.fromkeys(attributes))


def _find_references(address: str, resources: dict[str, Resource]) -> list[str]:
    # The lookarounds reject data.<address> and longer names: app vs app_logs.
    pattern = re.compile(rf"(?<![\w.-]){re.escape(address)}(?![\w-])")
    return [
        other.address
        for other in resources.values()
        if other.address != address and pattern.search(other.body)
    ]
