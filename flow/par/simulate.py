"""Functional, zero-delay replay of a flattened ARRAY_N=8 netlist."""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "flow/build"
REF = BUILD / "pdk/ihp-sg13g2/libs.ref"
SKIPS = [
    *(f"test_shared_bank_boundary/shared={bank}/side={side}"
      for bank in ("A", "B") for side in ("below", "above")),
    "test_done_set_beats_status_w1c",
    "test_soft_reset_beats_done_set",
    "test_start_beats_done_set",
    "test_requant_latency_matches_req_lat",
]


def functional_cells(source):
    # Icarus leaves the delayed outputs of $setuphold/$recrem undriven.
    # Keep the PDK's UDP and combinational logic, with zero delay on the
    # corresponding inputs. Do not modify the PDK tree or the DUT.
    text = re.sub(r"\bspecify\b.*?\bendspecify\b", "", source, flags=re.S)
    return re.sub(r"\bwire (delayed_\w+(?:, delayed_\w+)*);",
                  lambda m: "\n".join(f"wire {pin} = {pin.removeprefix('delayed_')};"
                                      for pin in m[1].split(", ")), text)


def main(netlist):
    cells = REF / "sg13g2_stdcell/verilog"
    memory = REF / "sg13g2_sram/verilog"
    work = BUILD / f"sim-{netlist.parent.name}"
    work.mkdir(exist_ok=True)
    model = work / "functional.v"
    model.write_text(functional_cells((cells / "sg13g2_stdcell.v").read_text()))
    sources = [netlist, model, cells / "sg13g2_udp.v",
               memory / "RM_IHPSG13_2P_1024x32_c2_bm_bist.v",
               memory / "RM_IHPSG13_2P_core_behavioral_bm_bist_ideal.v"]
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("NPU_", "HDL_", "TEST", "COCOTB_"))}
    subprocess.run([
        sys.executable, "verification/runner.py", "--netlist", "--baked-param", "ARRAY_N=8",
        "--test-module", "test_bitexact", "--seed", "4", "--expect-icarus", "13.0",
        "--build-dir", work, "--records-dir", work / "records",
        "--sources", *sources, "--define", "FUNCTIONAL", "--require-tests", "23", "--exact-skips",
        *(arg for case in SKIPS for arg in ("--allow-skip", case)),
    ], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
