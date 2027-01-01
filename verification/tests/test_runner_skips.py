"""Require the precise skipped case names for the gate-level replay."""
import unittest
from pathlib import Path

from verification.runner import suite_problems
from verification.tests.test_runner_count import case, write_xml


class ExactSkips(unittest.TestCase):
    def test_exact_skips_include_each_parameter_combination_once(self):
        path = write_xml("\n".join([case("pass"), case("bank/a", "skipped"),
                                    case("bank/b", "skipped")]))
        self.addCleanup(Path(path).unlink, True)
        self.assertEqual(suite_problems(path, 1, ["bank"]), [])
        self.assertEqual(suite_problems(path, 1, ["bank/b", "bank/a"], exact=True), [])
        for wrong in (["bank"], ["bank/a", "bank/a"], ["bank/a", "bank/b", "missing"]):
            self.assertTrue(suite_problems(path, 1, wrong, exact=True))

    def test_duplicate_executed_case_cannot_replace_a_missing_one(self):
        path = write_xml(case("pass") + case("pass"))
        self.addCleanup(Path(path).unlink, True)
        self.assertTrue(suite_problems(path, 2, [], exact=True))

    def test_case_cannot_both_pass_and_skip(self):
        path = write_xml(case("bank/a") + case("bank/a", "skipped"))
        self.addCleanup(Path(path).unlink, True)
        self.assertTrue(suite_problems(path, 1, ["bank/a"], exact=True))
