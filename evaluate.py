"""Compares the findings with expected.json for four ways of running the audit.

Case 001 has planted problems, so it shows what is found and what is missed.
Case 002 is hardened, so every finding there is a false alarm.
"""

import argparse
import json
import time
from dataclasses import dataclass, field

from aggregator import Aggregator
from core.config import OLLAMA_MODEL, PROJECT_ROOT
from core.logger import log
from core.ollama_client import OllamaClient
from models.audit_task import AREAS, AuditTask
from models.finding import Finding
from models.issue import Issue
from models.resource import Resource
from orchestrator import IGNORED_TYPES, Orchestrator
from prompts import SINGLE_AGENT_PROMPT
from terraform import load_locals, load_resources
from worker import Worker

SAMPLE_DATA = PROJECT_ROOT / "sample-data"
CASES = ("001", "002")
VARIANTS = {
    "single": "one agent, all code",
    "static": "workers, static plan",
    "llm": "workers, LLM plan",
    "full-code": "workers, all code for everyone",
}


@dataclass
class Score:
    hits: list[dict] = field(default_factory=list)
    missed: list[dict] = field(default_factory=list)
    extra: list[Issue] = field(default_factory=list)


def score(issues: list[Issue], expected: list[dict]) -> Score:
    """An issue matches by resource and attribute, whichever worker found it."""
    result = Score()
    for item in expected:
        found = any(matches(issue, item) for issue in issues)
        (result.hits if found else result.missed).append(item)
    result.extra = [
        issue for issue in issues if not any(matches(issue, e) for e in expected)
    ]
    return result


def matches(issue: Issue, expected: dict) -> bool:
    return (
        issue.resource == expected["resource"]
        and issue.attribute in expected["attributes"]
    )


def run_variant(
    llm, variant: str, resources: dict[str, Resource], locals_block: str
) -> tuple[list[Finding], list[str]]:
    """Returns the findings and the areas that failed.

    The tasks run one after another: this script measures quality, not speed.
    """
    worker = Worker(llm)
    everything = [r.address for r in resources.values() if r.type not in IGNORED_TYPES]
    if variant == "single":
        # The area is only a label here, the prompt covers all of them.
        tasks = [AuditTask("security", everything, "")]
    elif variant == "llm":
        tasks, _ = Orchestrator(llm).plan(list(resources.values()))
    else:
        tasks = Orchestrator(llm).static_plan(list(resources.values()))
        if variant == "full-code":
            tasks = [AuditTask(task.area, everything, "") for task in tasks]

    findings, failed = [], []
    for task in tasks:
        try:
            if variant == "single":
                findings += worker.audit(
                    SINGLE_AGENT_PROMPT, task, resources, locals_block
                )
            else:
                findings += worker.run(task, resources, locals_block)
        except Exception as exc:
            name = "all" if variant == "single" else task.area
            log(f"{variant}: {name} failed", repr(exc))
            failed.append(name)
    return findings, failed


def evaluate(llm, variant: str, case: str) -> None:
    path = SAMPLE_DATA / case
    expected = json.loads((path / "expected.json").read_text(encoding="utf-8"))
    start = time.perf_counter()
    findings, failed = run_variant(
        llm, variant, load_resources(path), load_locals(path)
    )
    seconds = time.perf_counter() - start
    result = score(Aggregator().aggregate(findings), expected["findings"])

    print(f"## {case}: {VARIANTS[variant]}\n")
    if expected["findings"]:
        print(f"Found: {len(result.hits)} / {len(expected['findings'])}")
        for area in AREAS:
            hits = sum(item["area"] == area for item in result.hits)
            total = sum(item["area"] == area for item in expected["findings"])
            print(f"- {area}: {hits} / {total}")
    print(f"Not expected: {len(result.extra)}")
    print(f"Failed: {', '.join(failed) or 'none'}")
    print(f"Time: {seconds:.0f} s\n")
    for item in result.missed:
        print(f"MISSED {item['resource']} {item['attributes'][0]}")
    for issue in result.extra:
        print(f"EXTRA  {issue.severity} {issue.resource} {issue.attribute}")
    print(flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--variant", choices=VARIANTS, help="default: all")
    parser.add_argument("--case", choices=CASES, help="default: all")
    args = parser.parse_args()

    llm = OllamaClient(OLLAMA_MODEL)
    print(f"# Evaluation of {OLLAMA_MODEL}\n")
    for variant in [args.variant] if args.variant else VARIANTS:
        for case in [args.case] if args.case else CASES:
            evaluate(llm, variant, case)


if __name__ == "__main__":
    main()
