"""Regression tests for the root lesson runner."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import learn  # noqa: E402


class LearnTest(unittest.TestCase):
    def test_chapter_and_design_ids_resolve_separately(self) -> None:
        available = learn.lessons()
        self.assertEqual(learn.resolve_lesson("3", available), ROOT / "03-consistent-hashing")
        self.assertEqual(learn.resolve_lesson("designs/01", available),
                         ROOT / "designs" / "01-url-shortener")
        self.assertEqual(learn.resolve_lesson("03-consistent-hashing", available),
                         ROOT / "03-consistent-hashing")

    @mock.patch.object(learn, "run")
    def test_demo_runs_from_the_chapter_directory(self, run: mock.Mock) -> None:
        run.return_value = 0
        self.assertEqual(learn.main(["demo", "03"]), 0)
        run.assert_called_once_with(["demo.py"], ROOT / "03-consistent-hashing")

    @mock.patch.object(learn, "run")
    def test_demo_forwards_options_after_the_lesson(self, run: mock.Mock) -> None:
        run.return_value = 0
        self.assertEqual(learn.main(["demo", "13", "--seed", "7"]), 0)
        run.assert_called_once_with(["demo.py", "--seed", "7"], ROOT / "13-idempotency-and-retries")

    @mock.patch.object(learn, "run")
    def test_design_demo_returns_the_child_exit_status(self, run: mock.Mock) -> None:
        run.return_value = 7
        self.assertEqual(learn.main(["demo", "designs/01", "--unknown"]), 7)
        run.assert_called_once_with(["demo.py", "--unknown"], ROOT / "designs" / "01-url-shortener")

    @mock.patch.object(learn, "run")
    def test_other_commands_still_reject_demo_options(self, run: mock.Mock) -> None:
        for command in ("list", "test", "check"):
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    learn.main([command, "--seed", "7"])
                self.assertEqual(error.exception.code, 2)
        run.assert_not_called()

    @mock.patch.object(learn, "run")
    def test_unknown_lesson_reports_usage_without_running_anything(self, run: mock.Mock) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit) as error:
                learn.main(["demo", "99"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("Unknown lesson", stderr.getvalue())
        run.assert_not_called()

    @mock.patch.object(learn, "run")
    def test_empty_lesson_id_is_unknown_and_runs_nothing(self, run: mock.Mock) -> None:
        for argv in (["demo", ""], ["test", ""]):
            with self.subTest(argv=argv):
                with contextlib.redirect_stderr(io.StringIO()) as stderr:
                    with self.assertRaises(SystemExit) as error:
                        learn.main(argv)
                self.assertEqual(error.exception.code, 2)
                self.assertIn("Unknown lesson", stderr.getvalue())
                run.assert_not_called()

    @mock.patch.object(learn, "test", return_value=0)
    def test_test_without_a_lesson_still_runs_everything(self, test: mock.Mock) -> None:
        self.assertEqual(learn.main(["test"]), 0)
        test.assert_called_once()
        self.assertTrue(test.call_args.kwargs["include_repo"])

    @mock.patch.object(learn, "run")
    def test_tests_propagate_failure_and_continue(self, run: mock.Mock) -> None:
        run.side_effect = [1, 0, 0]
        paths = list(learn.lessons().values())[:2]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(learn.test(paths, include_repo=True), 1)
        self.assertEqual(run.call_count, 3)


if __name__ == "__main__":
    unittest.main()
