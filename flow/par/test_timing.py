"""Check timing report parsing against the first extracted route."""
import gzip
import json
import unittest
from pathlib import Path

from timing import summarize


REPORTS = Path(__file__).parent / "records/20270101T083330Z/timing"


def log(corner):
    return gzip.decompress((REPORTS / f"{corner}.log.gz").read_bytes()).decode()


class TimingReports(unittest.TestCase):
    def test_replay(self):
        expected = json.loads((REPORTS / "summary.json").read_text())
        for corner in ("slow", "typ", "fast"):
            self.assertEqual(summarize(log(corner)), expected[corner])

    def test_empty_section_does_not_take_the_next_count(self):
        checks = summarize(log("fast"))["violations"]
        self.assertEqual(checks["max_slew"], 0)
        self.assertEqual(checks["max_capacitance"], 24)

    def test_absent_check_is_not_zero(self):
        with self.assertRaises(ValueError):
            summarize(log("fast").replace("Check max_fanout\n", ""))

    def test_ideal_clock_is_not_propagated(self):
        text = log("slow")
        name, arrival = text.split("Sink ", 1)[1].splitlines()[:2]
        ideal = text.replace(arrival, "(clk ^) r 0.000000:0.000000 f ---:---", 1)
        self.assertIn(name, summarize(ideal)["missing_propagation"])
