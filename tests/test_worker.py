import json
import unittest
from pathlib import Path

from models.audit_task import AuditTask
from models.finding import SEVERITIES, Finding
from prompts import AREA_PROMPTS, WORKER_PROMPT
from terraform import load_locals, load_resources
from worker import NO_PROBLEM, Worker

SAMPLE_DATA = Path(__file__).resolve().parent.parent / "sample-data"
NSG = "azurerm_network_security_group.app"
DISK = "azurerm_managed_disk.old_data"


class BuildFindingsSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resources = load_resources(SAMPLE_DATA / "001")

    def properties(self, *addresses: str) -> dict:
        task = AuditTask("network", list(addresses), "")
        schema = Worker(None).build_findings_schema(task, self.resources)
        return schema["properties"]["findings"]["items"]["properties"]

    def test_allows_only_resources_and_attributes_from_the_task(self) -> None:
        properties = self.properties(NSG)
        self.assertEqual(properties["resource"]["enum"], [NSG])
        self.assertEqual(
            properties["attribute"]["enum"], self.resources[NSG].attributes
        )
        self.assertEqual(
            properties["severity"]["enum"], [*SEVERITIES, NO_PROBLEM]
        )

    def test_lists_shared_attributes_once(self) -> None:
        attributes = self.properties(NSG, DISK)["attribute"]["enum"]
        self.assertEqual(len(attributes), len(set(attributes)))
        self.assertIn("security_rule.allow-ssh", attributes)
        self.assertIn("disk_size_gb", attributes)


class FakeClient:
    def __init__(self, response: str | Exception) -> None:
        self.response = response
        self.messages: list[dict] = []

    def chat(self, messages, schema=None) -> str:
        self.messages = messages
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def item(resource: str, attribute: str) -> dict[str, str]:
    return {
        "resource": resource,
        "attribute": attribute,
        "issue": "Something is wrong.",
        "severity": "high",
        "recommendation": "Fix it.",
    }


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resources = load_resources(SAMPLE_DATA / "001")
        self.locals_block = load_locals(SAMPLE_DATA / "001")

    def run_worker(self, client: FakeClient) -> list[Finding]:
        task = AuditTask("network", [NSG, DISK], "")
        return Worker(client).run(task, self.resources, self.locals_block)

    def respond(self, *items: dict[str, str]) -> list[Finding]:
        return self.run_worker(FakeClient(json.dumps({"findings": items})))

    def test_returns_findings_with_the_area_of_the_task(self) -> None:
        self.assertEqual(
            self.respond(item(NSG, "security_rule.allow-ssh")),
            [
                Finding(
                    area="network",
                    resource=NSG,
                    attribute="security_rule.allow-ssh",
                    issue="Something is wrong.",
                    severity="high",
                    recommendation="Fix it.",
                )
            ],
        )

    def test_rejects_an_attribute_of_another_resource(self) -> None:
        findings = self.respond(
            item(DISK, "security_rule.allow-ssh"), item(DISK, "disk_size_gb")
        )
        self.assertEqual([f.attribute for f in findings], ["disk_size_gb"])

    def test_drops_resources_marked_as_correct(self) -> None:
        correct = {**item(DISK, "disk_size_gb"), "severity": NO_PROBLEM}
        findings = self.respond(correct, item(NSG, "security_rule.allow-ssh"))
        self.assertEqual([f.resource for f in findings], [NSG])

    def test_accepts_an_empty_list(self) -> None:
        self.assertEqual(self.respond(), [])

    def test_does_not_hide_failures(self) -> None:
        with self.assertRaises(RuntimeError):
            self.run_worker(FakeClient(RuntimeError("Timed out")))
        with self.assertRaises(ValueError):
            self.run_worker(FakeClient("not json"))

    def test_prompt_has_the_instructions_and_only_the_assigned_code(self) -> None:
        client = FakeClient('{"findings": []}')
        self.run_worker(client)
        system, user = (message["content"] for message in client.messages)
        self.assertIn(WORKER_PROMPT, system)
        self.assertIn(AREA_PROMPTS["network"], system)
        self.assertIn(self.locals_block, user)
        self.assertIn(self.resources[NSG].body, user)
        self.assertIn(self.resources[DISK].body, user)
        self.assertEqual(user.count('resource "'), 2)


if __name__ == "__main__":
    unittest.main()
