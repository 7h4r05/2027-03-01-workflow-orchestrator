import json

from core.logger import log
from models.resource import Resource
from models.audit_task import AREAS, AuditTask
from prompts import ORCHESTRATOR_PROMPT
from typing import Any, Literal


PlanSource = Literal["llm", "static"]

# There is nothing to audit in these types.
IGNORED_TYPES = {"azurerm_resource_group"}

STATIC_AREAS = {
    "azurerm_virtual_network": ("network",),
    "azurerm_subnet": ("network",),
    "azurerm_network_interface": ("network",),
    "azurerm_network_security_group": ("network",),
    "azurerm_subnet_network_security_group_association": ("network",),
    "azurerm_private_endpoint": ("network",),
    "azurerm_private_dns_zone": ("network",),
    "azurerm_private_dns_zone_virtual_network_link": ("network",),
    "azurerm_public_ip": ("network", "cost"),
    "azurerm_mssql_firewall_rule": ("network", "security"),
    "azurerm_mssql_server": ("network", "security"),
    "azurerm_mssql_database": ("cost",),
    "azurerm_managed_disk": ("cost",),
    "azurerm_service_plan": ("cost",),
    "azurerm_storage_account": ("storage", "network", "cost"),
    "azurerm_storage_container": ("storage",),
    "azurerm_storage_management_policy": ("storage", "cost"),
    "azurerm_role_assignment": ("iam",),
    "azurerm_key_vault": ("iam",),
    "azurerm_linux_virtual_machine": ("network", "security", "cost"),
    "azurerm_linux_web_app": ("security",),
}

DEFAULT_AREAS = ("security",)
STATIC_REASON = "Assigned by resource type."


class Orchestrator:
    def __init__(self, llm):
        self.llm = llm

    def plan(self, resources: list[Resource]) -> tuple[list[AuditTask], PlanSource]:
        """Accept a list of resources - addresses:
        azurerm_network_security_group.app
        azurerm_managed_disk.old_data
        azurerm_role_assignment.ci_owner

        returns list of AuditTask and source
        """
        addresses = [
            resource.address
            for resource in resources
            if resource.type not in IGNORED_TYPES
        ]
        if not addresses:
            return [], "static"

        messages = [
            {"role": "system", "content": ORCHESTRATOR_PROMPT},
            {"role": "user", "content": "Resources:\n" + "\n".join(addresses)},
        ]
        try:
            content = self.llm.chat(messages, schema=self.build_plan_schema(addresses))
            tasks = self.parse_plan(content)
        except Exception as exc:
            # The audit can go on without the LLM plan, so any failure ends here.
            log("LLM plan failed, using the static plan", str(exc))
            return self.static_plan(resources), "static"

        return self.complete_plan(tasks, resources), "llm"

    def parse_plan(self, content: str) -> list[AuditTask]:
        tasks = [
            AuditTask(task["area"], task["resources"], task["reason"])
            for task in json.loads(content)["tasks"]
        ]
        if not tasks:
            raise ValueError("The plan has no tasks.")
        for task in tasks:
            if task.area not in AREAS:
                raise ValueError(f"Unknown area: {task.area}")
        return tasks

    def complete_plan(
        self, tasks: list[AuditTask], resources: list[Resource]
    ) -> list[AuditTask]:
        """Cleans up the LLM plan and assigns the resources it left out.

        A resource that already has any area is left as the LLM decided, even
        if STATIC_AREAS lists more areas for it.
        """
        static_tasks = self.static_plan(resources)
        known = {address for task in static_tasks for address in task.resources}

        # Dicts instead of lists: they keep the order and drop duplicates.
        assigned: dict[str, dict[str, None]] = {area: {} for area in AREAS}
        reasons: dict[str, str] = {}
        for task in tasks:
            reasons.setdefault(task.area, task.reason)
            for address in task.resources:
                if address in known:
                    assigned[task.area][address] = None

        missing = known - {a for addresses in assigned.values() for a in addresses}
        for task in static_tasks:
            added = [address for address in task.resources if address in missing]
            if added:
                log(f"Resources added to {task.area} by the code", added)
                assigned[task.area].update(dict.fromkeys(added))

        return [
            AuditTask(area, list(addresses), reasons.get(area, STATIC_REASON))
            for area, addresses in assigned.items()
            if addresses
        ]

    def static_plan(self, resources: list[Resource]) -> list[AuditTask]:
        """Builds the plan from STATIC_AREAS, without the LLM."""
        assigned: dict[str, list[str]] = {area: [] for area in AREAS}
        for resource in resources:
            if resource.type in IGNORED_TYPES:
                continue
            for area in STATIC_AREAS.get(resource.type, DEFAULT_AREAS):
                assigned[area].append(resource.address)

        return [
            AuditTask(area, addresses, STATIC_REASON)
            for area, addresses in assigned.items()
            if addresses
        ]

    def build_plan_schema(self, addresses: list[str]) -> dict[str, Any]:
        """JSON schema for the plan. The enums stop the model from inventing
        an area or a resource that does not exist."""
        return {
            "type": "object",
            "properties": {
                "tasks": {
                    "type": "array",
                    # Without the limits a small model can repeat items forever.
                    "maxItems": len(AREAS),
                    "items": {
                        "type": "object",
                        "properties": {
                            "area": {"type": "string", "enum": list(AREAS)},
                            "reason": {"type": "string"},
                            "resources": {
                                "type": "array",
                                "maxItems": len(addresses),
                                "items": {"type": "string", "enum": addresses},
                            },
                        },
                        "required": ["area", "reason", "resources"],
                    },
                },
            },
            "required": ["tasks"],
        }
