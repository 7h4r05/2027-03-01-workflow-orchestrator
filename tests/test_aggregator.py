import unittest

from aggregator import Aggregator
from models.audit_task import Area
from models.finding import Finding, Severity
from models.issue import Issue

NSG = "azurerm_network_security_group.app"
FIREWALL = "azurerm_mssql_firewall_rule.all"


def finding(area: Area, resource: str, attribute: str, severity: Severity) -> Finding:
    return Finding(
        area=area,
        resource=resource,
        attribute=attribute,
        issue=f"{severity} issue from {area}",
        severity=severity,
        recommendation=f"{severity} fix from {area}",
    )


class AggregateTests(unittest.TestCase):
    def aggregate(self, *findings: Finding) -> list[Issue]:
        return Aggregator().aggregate(list(findings))

    def test_keeps_different_attributes_of_one_resource_apart(self) -> None:
        issues = self.aggregate(
            finding("network", NSG, "security_rule.allow-ssh", "critical"),
            finding("network", NSG, "security_rule.allow-rdp", "critical"),
        )
        self.assertEqual(
            [issue.attribute for issue in issues],
            ["security_rule.allow-rdp", "security_rule.allow-ssh"],
        )

    def test_merges_the_same_problem_from_two_areas(self) -> None:
        issues = self.aggregate(
            finding("network", FIREWALL, "start_ip_address", "critical"),
            finding("security", FIREWALL, "start_ip_address", "critical"),
        )
        self.assertEqual(len(issues), 1)
        self.assertEqual(
            issues[0].severity_by_area,
            {"network": "critical", "security": "critical"},
        )
        self.assertFalse(issues[0].has_conflict)

    def test_highest_severity_wins_a_conflict(self) -> None:
        medium = finding("network", FIREWALL, "start_ip_address", "medium")
        critical = finding("security", FIREWALL, "start_ip_address", "critical")
        expected = Issue(
            resource=FIREWALL,
            attribute="start_ip_address",
            severity="critical",
            issue="critical issue from security",
            recommendation="critical fix from security",
            severity_by_area={"network": "medium", "security": "critical"},
        )
        for findings in ((medium, critical), (critical, medium)):
            with self.subTest(first=findings[0].area):
                issues = self.aggregate(*findings)
                self.assertEqual(issues, [expected])
                self.assertTrue(issues[0].has_conflict)

    def test_repeated_finding_from_one_area_is_not_a_conflict(self) -> None:
        issues = self.aggregate(
            finding("network", FIREWALL, "start_ip_address", "low"),
            finding("network", FIREWALL, "start_ip_address", "high"),
        )
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].severity_by_area, {"network": "high"})
        self.assertFalse(issues[0].has_conflict)

    def test_sorts_by_severity_then_resource_then_attribute(self) -> None:
        issues = self.aggregate(
            finding("cost", "a.disk", "size", "low"),
            finding("cost", "b.disk", "size", "medium"),
            finding("cost", "a.disk", "tier", "high"),
            finding("cost", "a.disk", "sku", "high"),
            finding("cost", "z.disk", "size", "critical"),
        )
        self.assertEqual(
            [(i.severity, i.resource, i.attribute) for i in issues],
            [
                ("critical", "z.disk", "size"),
                ("high", "a.disk", "sku"),
                ("high", "a.disk", "tier"),
                ("medium", "b.disk", "size"),
                ("low", "a.disk", "size"),
            ],
        )

    def test_accepts_no_findings(self) -> None:
        self.assertEqual(self.aggregate(), [])


if __name__ == "__main__":
    unittest.main()
