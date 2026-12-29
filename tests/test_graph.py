import threading
import unittest
from unittest.mock import patch

from graph import AuditGraph
from models.audit_task import AuditTask
from models.failure import Failure
from models.finding import Finding
from models.resource import Resource

LOCALS = "locals {\n}"


def finding(task: AuditTask) -> Finding:
    return Finding(task.area, task.resources[0], "resource", "", "low", "")


class AuditGraphTests(unittest.TestCase):
    def run_graph(
        self, areas: list[str], run_worker, max_concurrency: int = 4, **options
    ):
        """Runs the real graph with a fake orchestrator and fake workers."""
        tasks = [AuditTask(area, [f"{area}.main"], "") for area in areas]
        resources = {
            f"{area}.main": Resource(f"{area}.main", area, "", ["resource"], [])
            for area in areas
        }
        with (
            patch("graph.Orchestrator") as orchestrator,
            patch("graph.Worker") as worker,
            patch("graph.log"),
        ):
            orchestrator.return_value.plan.return_value = (tasks, "llm")
            orchestrator.return_value.static_plan.return_value = tasks
            worker.return_value.run.side_effect = run_worker
            return AuditGraph(None, **options).run(
                resources, LOCALS, max_concurrency
            )

    def test_collects_findings_from_all_workers(self) -> None:
        areas = ["network", "iam", "cost"]
        state = self.run_graph(areas, lambda task, *_: [finding(task)])
        self.assertCountEqual([f.area for f in state["findings"]], areas)
        self.assertCountEqual([area for area, _ in state["timings"]], areas)
        self.assertEqual(state["failures"], [])
        self.assertEqual(state["plan_source"], "llm")

    def test_worker_gets_only_its_own_resources(self) -> None:
        received = {}

        def run_worker(task, resources, locals_block):
            received[task.area] = (list(resources), locals_block)
            return []

        self.run_graph(["network", "iam"], run_worker)
        self.assertEqual(
            received,
            {"network": (["network.main"], LOCALS), "iam": (["iam.main"], LOCALS)},
        )

    def test_one_failure_keeps_the_other_results(self) -> None:
        def run_worker(task, *_):
            if task.area == "iam":
                raise RuntimeError("Timed out")
            return [finding(task)]

        state = self.run_graph(["network", "iam", "cost"], run_worker)
        self.assertCountEqual([f.area for f in state["findings"]], ["network", "cost"])
        self.assertEqual(state["failures"], [Failure("iam", "Timed out")])
        self.assertIn("iam", [area for area, _ in state["timings"]])

    def test_empty_plan_reaches_the_end(self) -> None:
        state = self.run_graph([], lambda *_: self.fail("No worker expected"))
        self.assertIn("report", state)
        self.assertEqual(state["findings"], [])

    def test_runs_in_parallel_up_to_the_limit(self) -> None:
        lock = threading.Lock()
        # Each worker waits for a second one, so a sequential graph would fail.
        pair = threading.Barrier(2, timeout=5)
        active = peak = 0

        def run_worker(task, *_):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            pair.wait()
            with lock:
                active -= 1
            return []

        state = self.run_graph(
            ["network", "storage", "iam", "cost"], run_worker, max_concurrency=2
        )
        self.assertEqual(state["failures"], [])
        self.assertEqual(peak, 2)

    def test_static_planner_does_not_use_the_llm_plan(self) -> None:
        state = self.run_graph(["iam"], lambda *_: [], planner="static")
        self.assertEqual(state["plan_source"], "static")
        self.assertEqual([task.area for task in state["tasks"]], ["iam"])

    def test_fail_area_breaks_only_the_chosen_worker(self) -> None:
        state = self.run_graph(
            ["iam", "cost"], lambda task, *_: [finding(task)], fail_area="iam"
        )
        self.assertEqual([f.area for f in state["failures"]], ["iam"])
        self.assertEqual([f.area for f in state["findings"]], ["cost"])
        self.assertIn("## Not audited", state["report"])


if __name__ == "__main__":
    unittest.main()
