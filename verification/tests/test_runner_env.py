"""Inherited variables must not change what ``runner.py`` simulates.

A real Icarus run of a one-wire DUT: the selected test fails, and the
environment asks cocotb for the passing one, another seed and another results
file. Needs iverilog and cocotb, like the rest of the gate.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parents[1] / "runner.py"

PROBE = '''\
import json
import os
from pathlib import Path

import cocotb


def report(name):
    Path(os.environ["NPU_RESULTS_FILE"]).write_text(json.dumps(
        {"ran": name, "seed": os.environ["NPU_SEED"]}))


@cocotb.test()
async def test_selected(dut):
    report("test_selected")
    assert False, "the selected test fails"


@cocotb.test()
async def test_other(dut):
    report("test_other")
'''


class InheritedEnvironment(unittest.TestCase):
    def test_conflicting_settings_do_not_reach_the_simulator(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "probe.v").write_text("module probe; endmodule\n")
            (tmp / "probe_tests.py").write_text(PROBE)
            stray = tmp / "stray.json"
            env = {
                **os.environ,
                "COCOTB_TEST_FILTER": "test_other",
                "NPU_SEED": "111",
                "NPU_RESULTS_FILE": str(stray),
            }
            run = subprocess.run(
                [sys.executable, str(RUNNER), "--toplevel", "probe",
                 "--sources", str(tmp / "probe.v"), "--baked-param", "PROBE=1",
                 "--test-module", "probe_tests", "--test-dir", str(tmp),
                 "--build-dir", str(tmp / "build"),
                 "--records-dir", str(tmp / "records"),
                 "--testcase", "test_selected", "--seed", "222"],
                env=env, capture_output=True, text=True,
            )
            log = run.stdout + run.stderr
            self.assertEqual(run.returncode, 1, log)
            [path] = (tmp / "records").glob("*/record.json")
            record = json.loads(path.read_text())
            self.assertFalse(record["passed"], log)
            self.assertEqual((record["tests"], record["failures"]), (1, 1))
            self.assertEqual(record["seed"], 222)
            self.assertEqual(record["results"],
                             {"ran": "test_selected", "seed": "222"})
            self.assertFalse(stray.exists())


if __name__ == "__main__":
    unittest.main()
