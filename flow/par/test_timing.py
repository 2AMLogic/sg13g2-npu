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

    def test_fallback_requires_propagated_falling_edge(self):
        text = log("slow")
        result = summarize(text, period=20)
        self.assertEqual(len(result["missing_propagation"]), result["clock_pins"])

    def test_missing_annotation(self):
        for before, after in [("wb_adr_i[1]", "wb_adr_i[2]"),
                              ("0 partially unannotated", "1 partially unannotated")]:
            with self.assertRaisesRegex(ValueError, "annotation"):
                summarize(log("fast").replace(before, after, 1))

    def test_sram_pulse_limit(self):
        with self.assertRaisesRegex(ValueError, "slow SRAM"):
            summarize(log("slow").replace("_CLK (high)    0.400000",
                                          "_CLK (high)    0.300000", 1))
