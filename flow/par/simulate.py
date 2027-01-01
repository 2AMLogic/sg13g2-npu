"""Functional, zero-delay replay of a flattened ARRAY_N=8 netlist."""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "flow/build"
REF = BUILD / "pdk/ihp-sg13g2/libs.ref"
# Split the long workloads into independent simulations. No case is split
# across processes. The last group includes both immediate-restart cases.
GROUPS = [
    ["test_workload_mm_fc"],
    ["test_workload_conv_3x3_a"],
    ["test_workload_conv_3x3_edge", "test_overlapped_fill"],
    [
        "test_workload_mm_smoke", "test_requant_edges", "test_k_extremes",
        "test_back_to_back", "test_reset_mid_run", "test_immediate_restart/reset=soft",
        "test_immediate_restart/reset=pin", "test_errors_write_nothing",
        "test_constrained_random", "test_bank_window_does_not_alias_bias",
        "test_register_readback_and_reset", "test_far_offsets_write_nothing",
        "test_stb_without_cyc", "test_bus_error_denied_and_unmapped",
        "test_soft_reset_mid_run", "test_irq_level_and_gate", "test_partial_sel_bank_window",
        "test_partial_sel_registers", "test_partial_sel_ctrl_status",
    ],
]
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
    work.mkdir()
    model = work / "functional.v"
    model.write_text(functional_cells((cells / "sg13g2_stdcell.v").read_text()))
    sources = [netlist, model, cells / "sg13g2_udp.v",
               memory / "RM_IHPSG13_2P_1024x32_c2_bm_bist.v",
               memory / "RM_IHPSG13_2P_core_behavioral_bm_bist_ideal.v"]
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("NPU_", "HDL_", "TEST", "COCOTB_"))}
    required = {case for group in GROUPS for case in group}
    if len(required) != 23 or len(required.union(SKIPS)) != 31:
        raise ValueError("expected 23 netlist cases and eight skips")

    def simulate(index):
        group = GROUPS[index]
        run = work / str(index)
        run.mkdir()
        selector = r"^test_bitexact\.(?:" + "|".join(map(re.escape, group)) + ")$"
        omitted = sorted(required.union(SKIPS).difference(group))
        with (run / "sim.log").open("x") as fp:
            subprocess.run([
                sys.executable, "verification/runner.py", "--netlist", "--baked-param", "ARRAY_N=8",
                "--test-module", "test_bitexact", "--seed", "4", "--expect-icarus", "13.0",
                "--build-dir", run, "--records-dir", run / "records", "--testcase", selector,
                "--sources", *sources, "--define", "FUNCTIONAL",
                "--require-tests", str(len(group)), "--exact-skips",
                *(arg for case in omitted for arg in ("--allow-skip", case)),
            ], cwd=ROOT, env=env, stdout=fp, stderr=subprocess.STDOUT, check=True)
        record, = (run / "records").glob("*/record.json")
        data = json.loads(record.read_text())
        if sorted(data["executed"]) != sorted(group) or not data["passed"]:
            raise ValueError(f"wrong executed cases in {record}")
        print(record, data["tests"], flush=True)
        return data

    with ThreadPoolExecutor(max_workers=len(GROUPS)) as pool:
        runs = list(pool.map(simulate, range(len(GROUPS))))
    executed = sorted(case for run in runs for case in run["executed"])
    skipped = sorted(set.intersection(*(set(run["skipped"]) for run in runs)))
    if executed != sorted(required) or skipped != sorted(SKIPS):
        raise ValueError("missing or duplicate cases")
    if any(run["source_sha256"] != runs[0]["source_sha256"] for run in runs):
        raise ValueError("simulation sources changed during replay")
    summary = dict(executed=executed, skipped=skipped, tests=len(executed),
                   failures=sum(r["failures"] for r in runs), runs=[r["id"] for r in runs],
                   source_sha256=runs[0]["source_sha256"])
    (work / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
