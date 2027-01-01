"""Functional, zero-delay replay of a flattened ARRAY_N=8 netlist."""
import argparse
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
    text = re.sub(r"\bspecify\b.*?\bendspecify\b", "", source, flags=re.DOTALL)
    return re.sub(r"\bwire (delayed_\w+(?:, delayed_\w+)*);",
                  lambda m: "\n".join(f"wire {pin} = {pin.removeprefix('delayed_')};"
                                      for pin in m[1].split(", ")), text)


def suite_names():
    cases = [case for group in GROUPS for case in group]
    suite = sorted(cases + SKIPS)
    if len(cases) != 23 or len(suite) != 31 or len(set(suite)) != 31:
        raise ValueError("expected 23 distinct netlist cases and eight distinct skips")
    return suite


def summarize(runs):
    """Verify both fresh and archived receipts, including filtered-out cases."""
    suite = suite_names()
    if len(runs) != len(GROUPS) or len({r["id"] for r in runs}) != len(runs):
        raise ValueError("missing or duplicate simulation run")
    sources = runs[0]["source_sha256"]
    for run, group in zip(runs, GROUPS):
        if (not run["passed"] or run["failures"] or run["suite_problems"]
                or run["tests"] != len(group) or sorted(run["executed"]) != sorted(group)):
            raise ValueError(f'{run["id"]}: failed, missing or duplicate cases')
        if not run["exact_skips"] or sorted(run["skipped"] + group) != suite:
            raise ValueError(f'{run["id"]}: unexpected or missing skips')
        if run["source_sha256"] != sources:
            raise ValueError(f'{run["id"]}: simulation sources changed during replay')
        for name, result in run["results"].items():
            if isinstance(result, dict) and result["mismatches"] != 0:
                raise ValueError(f'{run["id"]}: byte mismatch in {name}')
    executed = sorted(case for run in runs for case in run["executed"])
    return {
        "executed": executed,
        "skipped": sorted(set(suite) - set(executed)),
        "tests": len(executed),
        "failures": sum(r["failures"] for r in runs),
        "runs": [r["id"] for r in runs],
        "source_sha256": sources,
    }


def main(netlist, jobs):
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
    suite = set(suite_names())

    def simulate(index):
        group = GROUPS[index]
        run = work / str(index)
        run.mkdir()
        selector = r"^test_bitexact\.(?:" + "|".join(map(re.escape, group)) + ")$"
        omitted = sorted(suite.difference(group))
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
        print(record, data["tests"], flush=True)
        return data

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        runs = list(pool.map(simulate, range(len(GROUPS))))
    summary = summarize(runs)
    (work / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("netlist", type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, len(GROUPS) + 1),
                        default=len(GROUPS), help="limit concurrent simulators to bound memory use")
    args = parser.parse_args()
    main(args.netlist.resolve(), args.jobs)
