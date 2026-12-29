import argparse

from core.config import MAX_CONCURRENCY, OLLAMA_MODEL, PROJECT_ROOT
from core.logger import log
from core.ollama_client import OllamaClient
from graph import AuditGraph
from models.audit_task import AREAS
from terraform import load_locals, load_resources

REPORT_PATH = PROJECT_ROOT / "output" / "report.md"


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit an Azure subscription described in Terraform files."
    )
    parser.add_argument("path", help="directory with .tf files")
    parser.add_argument(
        "--planner",
        choices=("llm", "static"),
        default="llm",
        help="who assigns resources to areas (default: %(default)s)",
    )
    parser.add_argument(
        "--max-concurrency",
        type=positive_int,
        default=MAX_CONCURRENCY,
        metavar="N",
        help="how many workers run at the same time (default: %(default)s)",
    )
    parser.add_argument(
        "--fail-area",
        choices=AREAS,
        help="make the worker of this area fail, to see a partial report",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        resources = load_resources(args.path)
        locals_block = load_locals(args.path)
    except ValueError as exc:
        parser.error(str(exc))

    graph = AuditGraph(
        OllamaClient(OLLAMA_MODEL), planner=args.planner, fail_area=args.fail_area
    )
    report = graph.run(resources, locals_block, args.max_concurrency)["report"]

    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(report)
    log(f"Report saved to {REPORT_PATH}")


if __name__ == "__main__":
    main()
