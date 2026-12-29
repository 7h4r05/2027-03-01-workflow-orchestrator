import json
from typing import Any

from core.logger import log
from models.audit_task import AuditTask
from models.finding import SEVERITIES, Finding
from models.resource import Resource
from terraform import render_slice
from prompts import AREA_PROMPTS, WORKER_PROMPT

# A model that checks resources one by one also reports the correct ones. This
# value lets it say so. Without it, they come back as problems with severity "low".
NO_PROBLEM = "none"


class Worker:
    def __init__(self, llm):
        self.llm = llm

    def run(
        self, task: AuditTask, resources: dict[str, Resource], locals_block: str
    ) -> list[Finding]:
        prompt = f"{WORKER_PROMPT}\n{AREA_PROMPTS[task.area]}"
        return self.audit(prompt, task, resources, locals_block)

    def audit(
        self,
        prompt: str,
        task: AuditTask,
        resources: dict[str, Resource],
        locals_block: str,
    ) -> list[Finding]:
        code = render_slice(resources, task.resources, locals_block)
        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": "Resources:\n" + code},
        ]
        content = self.llm.chat(
            messages, schema=self.build_findings_schema(task, resources)
        )
        findings = []
        for item in json.loads(content)["findings"]:
            if item["severity"] == NO_PROBLEM:
                continue
            finding = Finding(area=task.area, **item)
            if finding.attribute in resources[finding.resource].attributes:
                findings.append(finding)
            else:
                log(f"Finding rejected in {task.area}: wrong attribute", item)
        return findings

    def build_findings_schema(
        self, task: AuditTask, resources: dict[str, Resource]
    ) -> dict[str, Any]:
        """JSON schema for the findings of one task.

        The attribute enum is shared by all resources in the task, so the schema
        cannot check that an attribute belongs to the chosen resource.
        """
        attributes = dict.fromkeys(
            attribute
            for address in task.resources
            for attribute in resources[address].attributes
        )
        properties = {
            "resource": {"type": "string", "enum": task.resources},
            "attribute": {"type": "string", "enum": list(attributes)},
            "issue": {"type": "string"},
            "severity": {"type": "string", "enum": [*SEVERITIES, NO_PROBLEM]},
            "recommendation": {"type": "string"},
        }
        return {
            "type": "object",
            "properties": {
                "findings": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": properties,
                        "required": list(properties),
                    },
                },
            },
            "required": ["findings"],
        }
