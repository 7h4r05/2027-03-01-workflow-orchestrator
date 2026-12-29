import json
import unittest
from pathlib import Path

from models.audit_task import AREAS, AuditTask
from models.resource import Resource
from orchestrator import IGNORED_TYPES, STATIC_AREAS, Orchestrator
from terraform import load_resources

SAMPLE_DATA = Path(__file__).resolve().parent.parent / "sample-data"


def resource(resource_type: str) -> Resource:
    return Resource(f"{resource_type}.main", resource_type, "", [], [])


class BuildPlanSchemaTests(unittest.TestCase):
    def test_allows_only_known_areas_and_given_addresses(self) -> None:
        addresses = ["azurerm_key_vault.main", "azurerm_managed_disk.old_data"]
        schema = Orchestrator(None).build_plan_schema(addresses)
        task = schema["properties"]["tasks"]["items"]["properties"]
        self.assertEqual(task["area"]["enum"], list(AREAS))
        self.assertEqual(task["resources"]["items"]["enum"], addresses)


class StaticPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.orchestrator = Orchestrator(None)

    def test_map_uses_only_known_areas(self) -> None:
        for areas in STATIC_AREAS.values():
            self.assertLessEqual(set(areas), set(AREAS))

    def test_assigns_every_resource_except_ignored(self) -> None:
        for case in ("001", "002"):
            with self.subTest(case=case):
                resources = load_resources(SAMPLE_DATA / case).values()
                tasks = self.orchestrator.static_plan(list(resources))
                self.assertEqual(
                    {address for task in tasks for address in task.resources},
                    {r.address for r in resources if r.type not in IGNORED_TYPES},
                )

    def test_gives_every_expected_finding_to_its_area(self) -> None:
        resources = load_resources(SAMPLE_DATA / "001").values()
        tasks = self.orchestrator.static_plan(list(resources))
        assigned = {task.area: task.resources for task in tasks}
        expected = json.loads(
            (SAMPLE_DATA / "001" / "expected.json").read_text(encoding="utf-8")
        )
        for finding in expected["findings"]:
            with self.subTest(issue=finding["issue"]):
                self.assertIn(finding["resource"], assigned[finding["area"]])

    def test_skips_areas_without_resources(self) -> None:
        tasks = self.orchestrator.static_plan(
            [resource("azurerm_key_vault"), resource("azurerm_resource_group")]
        )
        self.assertEqual([task.area for task in tasks], ["iam"])
        self.assertEqual(tasks[0].resources, ["azurerm_key_vault.main"])

    def test_sends_unknown_types_to_security(self) -> None:
        tasks = self.orchestrator.static_plan([resource("azurerm_new_service")])
        self.assertEqual([task.area for task in tasks], ["security"])


class CompletePlanTests(unittest.TestCase):
    def complete(self, tasks: list[AuditTask], *types: str) -> dict[str, list[str]]:
        resources = [resource(resource_type) for resource_type in types]
        completed = Orchestrator(None).complete_plan(tasks, resources)
        self.assertEqual(len({task.area for task in completed}), len(completed))
        return {task.area: task.resources for task in completed}

    def test_adds_a_resource_the_llm_left_out(self) -> None:
        tasks = [AuditTask("cost", ["azurerm_managed_disk.main"], "")]
        self.assertEqual(
            self.complete(tasks, "azurerm_managed_disk", "azurerm_key_vault"),
            {
                "iam": ["azurerm_key_vault.main"],
                "cost": ["azurerm_managed_disk.main"],
            },
        )

    def test_merges_repeated_areas_and_addresses(self) -> None:
        subnet, public_ip = "azurerm_subnet.main", "azurerm_public_ip.main"
        tasks = [
            AuditTask("network", [subnet, subnet], ""),
            AuditTask("network", [public_ip, subnet], ""),
        ]
        self.assertEqual(
            self.complete(tasks, "azurerm_subnet", "azurerm_public_ip"),
            {"network": [subnet, public_ip]},
        )

    def test_drops_empty_tasks_and_unknown_or_ignored_addresses(self) -> None:
        tasks = [
            AuditTask("storage", [], ""),
            AuditTask("security", ["azurerm_made_up.main"], ""),
            AuditTask("cost", ["azurerm_resource_group.main"], ""),
            AuditTask("iam", ["azurerm_key_vault.main"], ""),
        ]
        self.assertEqual(
            self.complete(tasks, "azurerm_key_vault", "azurerm_resource_group"),
            {"iam": ["azurerm_key_vault.main"]},
        )

    def test_keeps_the_areas_chosen_by_the_llm(self) -> None:
        vm = "azurerm_linux_virtual_machine.main"
        self.assertEqual(
            self.complete(
                [AuditTask("cost", [vm], "")], "azurerm_linux_virtual_machine"
            ),
            {"cost": [vm]},
        )


class FakeClient:
    def __init__(self, response: str | Exception) -> None:
        self.response = response
        self.request = ""

    def chat(self, messages, schema=None) -> str:
        self.request = json.dumps([messages, schema])
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class PlanTests(unittest.TestCase):
    def test_returns_the_llm_plan(self) -> None:
        task = {
            "area": "iam",
            "reason": "Access to secrets.",
            "resources": ["azurerm_key_vault.main"],
        }
        client = FakeClient(json.dumps({"tasks": [task]}))
        tasks, source = Orchestrator(client).plan([resource("azurerm_key_vault")])
        self.assertEqual(source, "llm")
        self.assertEqual(
            tasks, [AuditTask("iam", ["azurerm_key_vault.main"], "Access to secrets.")]
        )

    def test_uses_the_static_plan_when_the_llm_fails(self) -> None:
        resources = [resource("azurerm_key_vault")]
        for response in (
            RuntimeError("Timed out"),
            "not json",
            '{"tasks": []}',
            '{"tasks": [{"area": "iam"}]}',
            '{"tasks": [{"area": "dns", "reason": "", "resources": []}]}',
        ):
            with self.subTest(response=response):
                orchestrator = Orchestrator(FakeClient(response))
                tasks, source = orchestrator.plan(resources)
                self.assertEqual(source, "static")
                self.assertEqual(tasks, orchestrator.static_plan(resources))

    def test_does_not_ask_the_llm_without_resources(self) -> None:
        client = FakeClient("")
        tasks, _ = Orchestrator(client).plan([resource("azurerm_resource_group")])
        self.assertEqual(tasks, [])
        self.assertEqual(client.request, "")

    def test_does_not_send_ignored_resources_or_code_to_the_llm(self) -> None:
        client = FakeClient('{"tasks": []}')
        resources = load_resources(SAMPLE_DATA / "001").values()
        Orchestrator(client).plan(list(resources))
        self.assertIn("azurerm_key_vault.main", client.request)
        self.assertNotIn("azurerm_resource_group", client.request)
        self.assertNotIn("min_tls_version", client.request)


if __name__ == "__main__":
    unittest.main()
