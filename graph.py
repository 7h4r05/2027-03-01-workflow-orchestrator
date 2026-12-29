import operator
import time
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send
from core.config import MAX_CONCURRENCY
from core.logger import log
from models.resource import Resource
from models.finding import Finding
from models.failure import Failure
from models.audit_task import Area, AuditTask
from worker import Worker
from orchestrator import Orchestrator, PlanSource
from aggregator import Aggregator
from report import Report


class AuditState(TypedDict):
    resources: dict[str, Resource]
    locals_block: str
    tasks: list[AuditTask]
    plan_source: PlanSource
    findings: Annotated[list[Finding], operator.add]
    failures: Annotated[list[Failure], operator.add]
    timings: Annotated[list[tuple[str, float]], operator.add]
    report: str


class WorkerState(TypedDict):
    task: AuditTask
    resources: dict[str, Resource]
    locals_block: str


class AuditGraph:
    def __init__(
        self, llm, planner: PlanSource = "llm", fail_area: Area | None = None
    ):
        self.llm = llm
        self.planner = planner
        self.fail_area = fail_area
        self.graph = self.__build()

    def __build(self):
        graph = StateGraph(AuditState)
        graph.add_node("plan", self.plan)
        graph.add_node("worker", self.worker)
        graph.add_node("aggregate", self.aggregate)
        graph.add_edge(START, "plan")
        graph.add_conditional_edges("plan", self.fan_out, ["worker", "aggregate"])
        graph.add_edge("worker", "aggregate")
        graph.add_edge("aggregate", END)
        return graph.compile()

    def run(
        self,
        resources: dict[str, Resource],
        locals_block: str,
        max_concurrency: int = MAX_CONCURRENCY,
    ) -> AuditState:
        return self.graph.invoke(
            {"resources": resources, "locals_block": locals_block},
            config={"max_concurrency": max_concurrency},
        )

    def plan(self, state: AuditState):
        orchestrator = Orchestrator(self.llm)
        resources = list(state["resources"].values())
        if self.planner == "static":
            return {
                "plan_source": "static",
                "tasks": orchestrator.static_plan(resources),
            }

        tasks, source = orchestrator.plan(resources)
        return {"plan_source": source, "tasks": tasks}

    def aggregate(self, state: AuditState):
        issues = Aggregator().aggregate(state["findings"])
        report = Report(self.llm).build(issues, state["tasks"], state["failures"], state["timings"], state["plan_source"])
        return {"report": report}

    def worker(self, state: WorkerState):
        area = state["task"].area
        log(f"Worker {area} started")
        start = time.perf_counter()
        result = {}
        try:
            if area == self.fail_area:
                raise RuntimeError("Simulated failure (--fail-area).")
            result["findings"] = Worker(self.llm).run(
                state["task"], state["resources"], state["locals_block"]
            )
        except Exception as exc:
            log(f"Worker {area} failed", repr(exc))
            result["failures"] = [Failure(area, str(exc))]
        end = time.perf_counter()

        result["timings"] = [(area, end - start)]
        log(f"Worker {area} finished in {end - start:.1f}s")
        return result

    def fan_out(self, state: AuditState):
        if not state["tasks"]:
            return "aggregate"
        return [
            Send(
                "worker",
                {
                    "task": task,
                    "resources": {r: state["resources"][r] for r in task.resources},
                    "locals_block": state["locals_block"],
                },
            )
            for task in state["tasks"]
        ]
