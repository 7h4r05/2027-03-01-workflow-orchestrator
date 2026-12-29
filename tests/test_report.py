import unittest
from unittest.mock import patch

from models.audit_task import AuditTask
from models.failure import Failure
from models.issue import Issue
from report import Report

TASKS = [
    AuditTask("network", ["azurerm_subnet.app", "azurerm_public_ip.api"], ""),
    AuditTask("iam", ["azurerm_key_vault.main"], ""),
]
TIMINGS = [("iam", 180.04), ("network", 12.34)]

DISK = "azurerm_managed_disk.old_data"
FIREWALL = "azurerm_mssql_firewall_rule.all"


def issue(resource: str, text: str = "It is wrong.", **severity_by_area) -> Issue:
    severity = next(iter(severity_by_area.values()))
    return Issue(resource, "resource", severity, text, "Fix it.", severity_by_area)


class FakeClient:
    def __init__(self, response: str | Exception) -> None:
        self.response = response
        self.messages: list[dict] = []

    def chat(self, messages) -> str:
        self.messages = messages
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class SummaryTests(unittest.TestCase):
    def test_sends_the_totals_and_problems_to_the_llm(self) -> None:
        client = FakeClient("Fix the firewall first.")
        text = Report(client).generate_summary(
            [issue(FIREWALL, security="critical"), issue(DISK, cost="low")], []
        )
        self.assertEqual(text, "## Summary\n\nFix the firewall first.")
        self.assertEqual(
            client.messages[1]["content"],
            "Problems: 1 critical, 1 low\n\n"
            f"- critical: {FIREWALL}, resource: It is wrong.\n"
            f"- low: {DISK}, resource: It is wrong.",
        )

    def test_llm_failure_leaves_the_totals(self) -> None:
        client = FakeClient(RuntimeError("Timed out"))
        with patch("report.log"):
            text = Report(client).generate_summary([issue(DISK, cost="low")], [])
        self.assertIn("Problems: 1 low.", text)

    def test_does_not_ask_the_llm_without_problems(self) -> None:
        client = FakeClient("Unexpected")
        text = Report(client).generate_summary([], [])
        self.assertIn("No problems found.", text)
        self.assertEqual(client.messages, [])

    def test_says_when_the_report_is_incomplete(self) -> None:
        text = Report(None).generate_summary([], [Failure("iam", "Timed out")])
        self.assertIn("Not audited: iam.", text)


class FindingsTests(unittest.TestCase):
    def test_text_from_the_llm_does_not_break_the_table(self) -> None:
        text = Report(None).generate_findings([issue(DISK, "a | b\nc", cost="low")])
        self.assertEqual(
            text.splitlines()[-1],
            f"| low | {DISK} | resource | a \\| b c | Fix it. |",
        )


class ConflictsTests(unittest.TestCase):
    def test_lists_only_issues_with_a_conflict(self) -> None:
        text = Report(None).generate_conflicts(
            [issue(FIREWALL, security="critical", network="medium"),
             issue(DISK, cost="low")]
        )
        self.assertIn(
            f"- `{FIREWALL}` resource: security=critical, network=medium", text
        )
        self.assertNotIn(DISK, text)

    def test_is_empty_without_conflicts(self) -> None:
        self.assertEqual(
            Report(None).generate_conflicts([issue(DISK, cost="low")]), ""
        )


class BuildTests(unittest.TestCase):
    def test_joins_the_sections_in_order(self) -> None:
        text = Report(FakeClient("Summary text.")).build(
            [issue(FIREWALL, security="critical", network="medium")],
            TASKS, [Failure("iam", "Timed out")], TIMINGS, "llm",
        )
        self.assertEqual(
            [line for line in text.splitlines() if line.startswith("## ")],
            ["## Summary", "## Findings", "## Conflicts", "## Not audited", "## Run"],
        )
        self.assertIn("\n\n## Findings\n\n|", text)


class NotAuditedTests(unittest.TestCase):
    def generate(self, *failures: Failure) -> str:
        return Report(None).generate_not_audited(TASKS, list(failures))

    def test_shows_the_area_error_and_its_resources(self) -> None:
        text = self.generate(Failure("iam", "Timed out while waiting for Ollama."))
        self.assertIn("## Not audited", text)
        self.assertIn("**iam**: Timed out while waiting for Ollama.", text)
        self.assertIn("`azurerm_key_vault.main`", text)
        self.assertNotIn("azurerm_subnet.app", text)

    def test_keeps_a_multiline_error_in_one_line(self) -> None:
        text = self.generate(Failure("iam", "HTTP error:\n\n# details"))
        self.assertIn("**iam**: HTTP error: # details\n", text)

    def test_is_empty_without_failures(self) -> None:
        self.assertEqual(self.generate(), "")


class RunSummaryTests(unittest.TestCase):
    def test_shows_the_plan_and_every_worker(self) -> None:
        text = Report(None).generate_run_summary(
            TASKS, [Failure("iam", "Timed out")], TIMINGS, "llm"
        )
        self.assertIn("Plan: llm, workers: 2", text)
        self.assertIn("| network | 2 | ok | 12.3 s |", text)
        self.assertIn("| iam | 1 | failed | 180.0 s |", text)

    def test_accepts_an_empty_plan(self) -> None:
        text = Report(None).generate_run_summary([], [], [], "static")
        self.assertIn("Plan: static, workers: 0", text)
        self.assertNotIn("|", text)


if __name__ == "__main__":
    unittest.main()
