import json
import tempfile
import unittest
from pathlib import Path

from models.audit_task import AREAS
from models.finding import SEVERITIES
from terraform import load_locals, load_resources, render_slice

SAMPLE_DATA = Path(__file__).resolve().parent.parent / "sample-data"


class LoadResourcesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resources = load_resources(SAMPLE_DATA / "001")

    def load(self, source: str):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "main.tf").write_text(source, encoding="utf-8")
            return load_resources(directory)

    def test_reads_every_resource(self) -> None:
        self.assertEqual(len(self.resources), 25)
        self.assertEqual(len(load_resources(SAMPLE_DATA / "002")), 28)

    def test_finds_unused_resources(self) -> None:
        for address in (
            "azurerm_managed_disk.old_data",
            "azurerm_public_ip.old_gateway",
        ):
            self.assertEqual(self.resources[address].referenced_by, [])

    def test_finds_references(self) -> None:
        self.assertEqual(
            self.resources["azurerm_public_ip.api"].referenced_by,
            ["azurerm_network_interface.api"],
        )

    def test_reference_must_match_the_whole_address(self) -> None:
        resources = self.load(
            'resource "a_disk" "app" {\n  size = 1\n}\n\n'
            'resource "a_vm" "one" {\n  disk = a_disk.app_logs.id\n}\n\n'
            'resource "a_vm" "two" {\n  disk = data.a_disk.app.id\n}\n'
        )
        self.assertEqual(resources["a_disk.app"].referenced_by, [])

    def test_lists_attributes(self) -> None:
        for address, attribute in (
            ("azurerm_storage_account.invoices", "min_tls_version"),
            ("azurerm_linux_web_app.web", "site_config.ftps_state"),
            ("azurerm_network_security_group.app", "security_rule.allow-ssh"),
            ("azurerm_managed_disk.old_data", "resource"),
        ):
            self.assertIn(attribute, self.resources[address].attributes)

    def test_rejects_resources_it_cannot_read(self) -> None:
        with self.assertRaises(ValueError):
            self.load('  resource "a_disk" "app" {\n  }\n')

    def test_rejects_a_directory_without_terraform(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                load_resources(directory)


class RenderSliceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resources = load_resources(SAMPLE_DATA / "001")

    def test_contains_only_assigned_resources(self) -> None:
        text = render_slice(self.resources, ["azurerm_public_ip.api"])
        self.assertEqual(text.count('resource "'), 1)
        self.assertIn('resource "azurerm_public_ip" "api"', text)
        self.assertIn("# referenced by: azurerm_network_interface.api", text)

    def test_marks_unused_resources_and_adds_locals(self) -> None:
        text = render_slice(
            self.resources,
            ["azurerm_managed_disk.old_data"],
            load_locals(SAMPLE_DATA / "001"),
        )
        self.assertTrue(text.startswith("locals {"))
        self.assertIn('environment = "dev"', text)
        self.assertIn("# referenced by: nothing", text)


class ExpectedFindingsTests(unittest.TestCase):
    def test_match_the_terraform_code(self) -> None:
        for case in ("001", "002"):
            resources = load_resources(SAMPLE_DATA / case)
            expected = json.loads(
                (SAMPLE_DATA / case / "expected.json").read_text(encoding="utf-8")
            )
            for finding in expected["findings"]:
                with self.subTest(case=case, issue=finding["issue"]):
                    self.assertIn(finding["area"], AREAS)
                    self.assertIn(finding["severity"], SEVERITIES)
                    self.assertLessEqual(
                        set(finding["attributes"]),
                        set(resources[finding["resource"]].attributes),
                    )


if __name__ == "__main__":
    unittest.main()
