import json
import unittest
from unittest.mock import patch

from evaluate import SAMPLE_DATA, VARIANTS, run_variant, score
from models.issue import Issue
from terraform import load_locals, load_resources

NSG = "azurerm_network_security_group.app"


def issue(attribute: str) -> Issue:
    return Issue(NSG, attribute, "high", "", "", {"network": "high"})


class FakeClient:
    """Answers every worker with one finding about its first resource."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.fail_on = fail_on
        self.prompts: list[tuple[str, str]] = []

    def chat(self, messages, schema=None) -> str:
        system, user = (message["content"] for message in messages)
        if "tasks" in schema["properties"]:
            raise RuntimeError("No LLM plan")
        self.prompts.append((system, user))
        if self.fail_on and self.fail_on in system:
            raise RuntimeError("Timed out")
        fields = schema["properties"]["findings"]["items"]["properties"]
        finding = {
            "resource": fields["resource"]["enum"][0],
            "attribute": "resource",
            "issue": "",
            "severity": "low",
            "recommendation": "",
        }
        return json.dumps({"findings": [finding]})


class ScoreTests(unittest.TestCase):
    def test_splits_hits_missed_and_extra(self) -> None:
        ssh = {"resource": NSG, "attributes": ["security_rule.allow-ssh"]}
        rdp = {"resource": NSG, "attributes": ["security_rule.allow-rdp"]}
        result = score([issue("security_rule.allow-ssh"), issue("tags")], [ssh, rdp])
        self.assertEqual(result.hits, [ssh])
        self.assertEqual(result.missed, [rdp])
        self.assertEqual([i.attribute for i in result.extra], ["tags"])

    def test_two_attributes_of_one_problem_count_once(self) -> None:
        expected = [{"resource": NSG, "attributes": ["name", "tags"]}]
        result = score([issue("name"), issue("tags")], expected)
        self.assertEqual(len(result.hits), 1)
        self.assertEqual(result.extra, [])


class RunVariantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resources = load_resources(SAMPLE_DATA / "001")
        self.locals_block = load_locals(SAMPLE_DATA / "001")

    def run_variant(self, variant: str, client: FakeClient):
        with patch("evaluate.log"), patch("orchestrator.log"):
            return run_variant(client, variant, self.resources, self.locals_block)

    def test_number_of_requests_and_size_of_the_input(self) -> None:
        for variant, requests, sees_everything in (
            ("single", 1, True),
            ("static", 5, False),
            ("llm", 5, False),
            ("full-code", 5, True),
        ):
            with self.subTest(variant=variant):
                client = FakeClient()
                self.run_variant(variant, client)
                self.assertEqual(len(client.prompts), requests)
                for _, code in client.prompts:
                    self.assertEqual(code.count('\nresource "') == 24, sees_everything)
        self.assertEqual(len(VARIANTS), 4)

    def test_one_failed_worker_does_not_stop_the_evaluation(self) -> None:
        client = FakeClient(fail_on="Your area: storage.")
        findings, failed = self.run_variant("static", client)
        self.assertEqual(failed, ["storage"])
        self.assertEqual(len(findings), 4)


if __name__ == "__main__":
    unittest.main()
