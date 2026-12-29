from collections import Counter
from core.logger import log
from models.audit_task import AuditTask
from models.failure import Failure
from models.issue import Issue
from models.finding import SEVERITIES
from orchestrator import PlanSource
from prompts import SUMMARY_PROMPT


def table_cell(text: str) -> str:
    """Keeps text from the LLM in one cell of a Markdown table."""
    return " ".join(text.split()).replace("|", "\\|")


class Report:
    def __init__(self, llm):
        self.llm = llm

    def build(
        self,
        issues: list[Issue],
        tasks: list[AuditTask],
        failures: list[Failure],
        timings: list[tuple[str, float]],
        plan_source: PlanSource,
    ) -> str:
        summary = self.generate_summary(issues, failures)
        findings = self.generate_findings(issues)
        conflicts = self.generate_conflicts(issues)
        not_audited = self.generate_not_audited(tasks, failures)
        run_summary = self.generate_run_summary(
            tasks, failures, timings, plan_source
        )

        sections = [summary, findings, conflicts, not_audited, run_summary]
        return "\n\n".join(s.strip() for s in sections if s.strip()) + "\n"


    def generate_summary(self, issues: list[Issue], failures: list[Failure]) -> str:
        if issues:
            content = self.summarize(issues)
        else:
            content = "No problems found."

        if failures:
            areas = ", ".join(failure.area for failure in failures)
            content += f"\n\nThis report is incomplete. Not audited: {areas}."
        return f"## Summary\n\n{content}"

    def summarize(self, issues: list[Issue]) -> str:
        count = Counter(issue.severity for issue in issues)
        totals = ", ".join(f"{count[s]} {s}" for s in SEVERITIES if count[s])
        problems = "\n".join(
            f"- {i.severity}: {i.resource}, {i.attribute}: {i.issue}" for i in issues
        )
        try:
            return self.llm.chat(
                [
                    {"role": "system", "content": SUMMARY_PROMPT},
                    {"role": "user", "content": f"Problems: {totals}\n\n{problems}"},
                ]
            )
        except Exception as exc:
            log("Summary failed", repr(exc))
            return f"Problems: {totals}."

    def generate_conflicts(self, issues: list[Issue]) -> str:
        conflicts = []
        for issue in issues:
            if issue.has_conflict:
                ratings = ", ".join(
                    f"{area}={severity}"
                    for area, severity in issue.severity_by_area.items()
                )
                conflicts.append(f"- `{issue.resource}` {issue.attribute}: {ratings}")
        if not conflicts:
            return ""
        return "\n".join(["## Conflicts", "", *conflicts])

    def generate_findings(self, issues: list[Issue]) -> str:
        if not issues:
            return ""

        lines = [
            "## Findings",
            "",
            "| Severity | Resource | Attribute | Issue | Recommendation |",
            "|---|---|---|---|---|",
        ]
        for i in issues:
            lines.append(
                f"| {i.severity} | {i.resource} | {i.attribute} "
                f"| {table_cell(i.issue)} | {table_cell(i.recommendation)} |"
            )
        return "\n".join(lines)

    def generate_not_audited(
        self, tasks: list[AuditTask], failures: list[Failure]
    ) -> str:
        """Lists the areas whose worker failed, so a gap never looks like "no issues"."""
        if not failures:
            return ""

        resources = {task.area: task.resources for task in tasks}
        lines = ["## Not audited", ""]
        for failure in failures:
            error = " ".join(failure.error.split()) or "Unknown error"
            addresses = ", ".join(f"`{a}`" for a in resources[failure.area])
            lines.append(f"- **{failure.area}**: {error}")
            lines.append(f"  - Resources not checked in this area: {addresses}")
        return "\n".join(lines)

    def generate_run_summary(
        self,
        tasks: list[AuditTask],
        failures: list[Failure],
        timings: list[tuple[str, float]],
        plan_source: PlanSource,
    ) -> str:
        lines = ["## Run", "", f"Plan: {plan_source}, workers: {len(tasks)}"]
        if not tasks:
            return "\n".join(lines)

        failed = {failure.area for failure in failures}
        seconds = dict(timings)
        lines += ["", "| Area | Resources | Status | Time |", "|---|---|---|---|"]
        for task in tasks:
            status = "failed" if task.area in failed else "ok"
            lines.append(
                f"| {task.area} | {len(task.resources)} | {status} "
                f"| {seconds[task.area]:.1f} s |"
            )
        return "\n".join(lines)
