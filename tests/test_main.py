import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main

CASE = str(Path(__file__).resolve().parent.parent / "sample-data" / "001")


class MainTests(unittest.TestCase):
    def run_main(self, *args: str):
        """Runs main() with a fake graph. Returns the mock, stdout and the file."""
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("main.REPORT_PATH", Path(directory, "output", "report.md")),
            patch("main.AuditGraph") as graph,
            patch("main.log"),
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            graph.return_value.run.return_value = {"report": "# Zażółć\n"}
            main.main(list(args))
            saved = main.REPORT_PATH.read_text(encoding="utf-8")
        return graph, stdout.getvalue(), saved

    def test_prints_and_saves_the_report(self) -> None:
        _, printed, saved = self.run_main(CASE)
        self.assertEqual(saved, "# Zażółć\n")
        self.assertIn(saved, printed)

    def test_passes_the_options_to_the_graph(self) -> None:
        graph, _, _ = self.run_main(
            CASE, "--planner", "static", "--max-concurrency", "2", "--fail-area", "iam"
        )
        self.assertEqual(
            graph.call_args.kwargs, {"planner": "static", "fail_area": "iam"}
        )
        resources, locals_block, max_concurrency = graph.return_value.run.call_args.args
        self.assertEqual(len(resources), 25)
        self.assertIn("locals {", locals_block)
        self.assertEqual(max_concurrency, 2)

    def test_rejects_wrong_arguments(self) -> None:
        for args in (
            [],
            ["no-such-directory"],
            [CASE, "--max-concurrency", "0"],
            [CASE, "--fail-area", "dns"],
        ):
            with (
                self.subTest(args=args),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                main.main(args)


if __name__ == "__main__":
    unittest.main()
