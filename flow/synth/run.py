#!/usr/bin/env python3
"""Synthesize npu_top (ARRAY_N=8) onto sg13g2_stdcell and run pre-layout STA.

  python3 flow/pdk/fetch.py
  python3 flow/synth/run.py

Yosys maps the logic; the four SRAM macros are blackboxes taken from their
Liberty. OpenSTA (inside openroad) then times the netlist at every corner that
has both a stdcell and an SRAM Liberty view. Each run adds one record under
flow/synth/records/ (append-only). No timing closure is claimed: the netlist is
unplaced, unbuffered, with an ideal clock and no wire parasitics.
"""

import argparse
import json
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "flow" / "pdk"))
import fetch  # noqa: E402

TOP = "npu_top"
ARRAY_N = 8
MACRO = "RM_IHPSG13_2P_1024x32_c2_bm_bist"
CLOCK_NS = 10.0      # the README's draft 100 MHz target; NOT a ratified clock
IO_DELAY_NS = 2.0    # assumed external input and output delay
RTL = [f"rtl/npu_{m}.v" for m in
       ("top", "host", "ctrl", "banks", "array", "pe", "requant")
       ] + ["rtl/pdk/sg13g2/npu_sram_bank.v"]
# (name, stdcell corner, SRAM corner, note)
CORNERS = [
    ("slow", "slow_1p08V_125C", "slow_1p08V_125C", "matched"),
    ("typ", "typ_1p20V_25C", "typ_1p20V_25C", "matched"),
    ("fast", "fast_1p32V_m40C", "fast_1p32V_m55C",
     "temperature mismatch: stdcell -40 C, SRAM -55 C"),
]
UNPAIRED = [
    "stdcell slow_1p35V_125C, typ_1p50V_25C, fast_1p65V_m40C: a different "
    "supply domain, no SRAM Liberty at these voltages (and outside 1.2 V +/- 10 %)",
    "slow process at -40 C (cold slow) and fast process at 125 C (hot fast): "
    "no stdcell and no SRAM Liberty",
]


def sha(path):
    return fetch.digest(Path(path).read_bytes())


def ys_quote(path):
    """A path as one argument of a Yosys script command."""
    s = str(path)
    if '"' in s or "\n" in s:
        sys.exit(f"Yosys cannot take this path: {s!r}")
    return f'"{s}"'


def tcl_quote(path):
    """A path as one Tcl word, with no substitution."""
    return '"' + re.sub(r'([\\"$\[\]])', r"\\\1", str(path)) + '"'


def run(cmd, log):
    out = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    log.write_text(out.stdout + out.stderr)
    if out.returncode:
        sys.exit(f"{cmd[0]} failed, see {log}")
    return out.stdout


def trim_violators(text, keep=10):
    """Keep the first few rows of each violator table; say how many were cut."""
    out, kept, cut = [], 0, 0
    for line in text.splitlines():
        if "(VIOLATED)" in line and not line.lstrip().startswith("-"):
            if kept >= keep:
                cut += 1
                continue
            kept += 1
        else:
            if cut:
                out.append(f"... {cut} more violating rows omitted")
            kept = cut = 0
        out.append(line)
    if cut:
        out.append(f"... {cut} more violating rows omitted")
    return "\n".join(out) + "\n"


def version(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True,
                          check=True).stdout.strip().splitlines()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribute-ties", action="store_true",
                        help="give each constant load its own tie cell for physical design")
    parser.add_argument("--booth-map", action="store_true",
                        help="use Booth multipliers and one slow-corner ABC mapping pass")
    args = parser.parse_args()
    tie_map = "hilomap" if args.distribute_ties else "hilomap -singleton"
    pdk = fetch.root() / "ihp-sg13g2" / "libs.ref"
    for path, want in fetch.pins()["files"].items():
        f = fetch.root() / path
        if not f.is_file() or sha(f) != want:
            sys.exit(f"{f}: missing or wrong hash; run flow/pdk/fetch.py")

    def std_lib(c):
        return pdk / "sg13g2_stdcell" / "lib" / f"sg13g2_stdcell_{c}.lib"

    def sram_lib(c):
        return pdk / "sg13g2_sram" / "lib" / f"{MACRO}_{c}.lib"

    build = REPO / "flow" / "build" / "synth"
    build.mkdir(parents=True, exist_ok=True)
    netlist = build / f"{TOP}.v"
    stat_json = build / "stat.json"
    corner = "slow_1p08V_125C" if args.booth_map else "typ_1p20V_25C"
    cells = std_lib(corner)
    # Avoid rewriting the requantizer's wide prefix adders into carry chains
    # in the generic ABC pass before mapping to SG13G2.
    synth_flags = " -booth -noabc" if args.booth_map else ""
    abc_flags = " -script +strash;&get,-n;&nf;&put" if args.booth_map else ""
    ys = build / "synth.ys"
    ys.write_text("\n".join([
        f"read_liberty -lib {ys_quote(cells)}",
        f"read_liberty -lib {ys_quote(sram_lib(corner))}",
        f"read_verilog -sv -DNPU_SRAM_MACRO {' '.join(map(ys_quote, RTL))}",
        f"chparam -set ARRAY_N {ARRAY_N} {TOP}",
        f"synth -top {TOP} -flatten{synth_flags}",
        f"dfflibmap -liberty {ys_quote(cells)}",
        f"abc -liberty {ys_quote(cells)}{abc_flags}",
        "setundef -zero",
        f"{tie_map} -hicell sg13g2_tiehi L_HI -locell sg13g2_tielo L_LO",
        "splitnets",
        "opt_clean -purge",
        "check -assert",
        f"tee -q -o {ys_quote(stat_json)} stat -json -liberty {ys_quote(cells)} "
        f"-liberty {ys_quote(sram_lib(corner))}",
        f"write_verilog -noattr -noexpr -nohex -nodec {ys_quote(netlist)}",
    ]) + "\n")
    run(["yosys", "-q", "-l", str(build / "yosys.log"), "-s", str(ys)],
        build / "yosys.out")

    stat = json.loads(stat_json.read_text())["design"]
    by_type = stat["num_cells_by_type"]
    macros = by_type.get(MACRO, 0)
    unmapped = sorted(t for t in by_type
                      if t != MACRO and not t.startswith("sg13g2_"))
    if unmapped or macros != 4:
        sys.exit(f"bad netlist: unmapped={unmapped} macros={macros}")

    lef = [pdk / "sg13g2_stdcell" / "lef" / "sg13g2_tech.lef",
           pdk / "sg13g2_stdcell" / "lef" / "sg13g2_stdcell.lef",
           pdk / "sg13g2_sram" / "lef" / f"{MACRO}.lef"]
    timing, reports = {}, {}
    for name, sc, sc_sram, note in CORNERS:
        tcl = build / f"sta_{name}.tcl"
        tcl.write_text("\n".join(
            [f"read_lef {tcl_quote(f)}" for f in lef] + [
                f"read_liberty {tcl_quote(std_lib(sc))}",
                f"read_liberty {tcl_quote(sram_lib(sc_sram))}",
                f"read_verilog {tcl_quote(netlist)}",
                f"link_design {TOP}",
                f"create_clock -name clk -period {CLOCK_NS} [get_ports clk]",
                "set ins [all_inputs -no_clocks]",
                f"set_input_delay {IO_DELAY_NS} -clock clk $ins",
                f"set_output_delay {IO_DELAY_NS} -clock clk [all_outputs]",
                "check_setup -verbose",
                "report_worst_slack -max -digits 3",
                "report_worst_slack -min -digits 3",
                "report_tns -max -digits 3",
                "report_clock_min_period",
                "report_checks -path_delay max -fields {slew cap fanout} -digits 3",
                "report_checks -path_delay min -digits 3",
                "report_check_types -max_slew -max_capacitance -max_fanout "
                "-violators",
            ]) + "\n")
        # Relative: OpenROAD puts its script argument through Tcl unquoted.
        out = run(["openroad", "-no_init", "-exit", str(tcl.relative_to(REPO))],
                  build / f"sta_{name}.log")

        def num(pattern):
            m = re.search(pattern, out)
            if not m:
                sys.exit(f"{name}: no match for {pattern!r} in the STA report")
            return float(m.group(1))

        timing[name] = {
            "stdcell_lib": std_lib(sc).name,
            "sram_lib": sram_lib(sc_sram).name,
            "pairing": note,
            "setup_worst_slack_ns": num(r"worst slack max (-?[\d.]+)"),
            "hold_worst_slack_ns": num(r"worst slack min (-?[\d.]+)"),
            "setup_tns_ns": num(r"tns max (-?[\d.]+)"),
            "min_period_ns": num(r"period_min = ([\d.]+)"),
            # Violator-table rows start in column 0; path slacks do not.
            "max_slew_cap_fanout_violations": len(re.findall(
                r"^\S.*\(VIOLATED\)", out, re.M)),
        }
        reports[f"sta_{name}.txt"] = trim_violators(out.replace(str(REPO) + "/", ""))

    def git(*a):
        return subprocess.run(["git", *a], cwd=REPO, capture_output=True,
                              text=True, check=True).stdout.strip()

    now = datetime.now(timezone.utc)
    rid = uuid.uuid4().hex[:8]
    record = {
        "id": rid,
        "utc": now.isoformat(),
        "rtl_commit": git("rev-parse", "HEAD"),
        "sources_dirty": bool(git("status", "--porcelain", "--", *RTL,
                                  "flow/synth/run.py", "flow/pdk")),
        "source_sha256": {f: sha(REPO / f) for f in RTL},
        "tools": {"yosys": version("yosys", "-V"),
                  "openroad": version("openroad", "-version")},
        "pdk": {k: fetch.pins()[k] for k in ("repository", "commit", "release")},
        "top": TOP,
        "parameters": {"ARRAY_N": ARRAY_N},
        "synthesis": {
            "mapping_lib": cells.name,
            "booth_map": args.booth_map,
            "distributed_ties": args.distribute_ties,
            "cell_count_total": stat["num_cells"],
            "stdcell_count": stat["num_cells"] - macros,
            "macro": MACRO,
            "macro_count": macros,
            "flip_flop_count": sum(n for t, n in by_type.items()
                                   if t.startswith(("sg13g2_df", "sg13g2_sdf"))),
            "cells_by_type": by_type,
            "liberty_area_um2": stat.get("area"),
            "netlist_sha256": sha(netlist),
        },
        "sta": {
            "stage": "pre-layout: no placement, buffering, clock tree or wires",
            "timing_closure_claimed": False,
            "clock_period_ns": CLOCK_NS,
            "io_delay_ns": IO_DELAY_NS,
            "corners": timing,
            "unpaired_or_missing_corners": UNPAIRED,
        },
    }
    rec = HERE / "records" / f"{now.strftime('%Y%m%dT%H%M%SZ')}-{rid}"
    rec.mkdir(parents=True, exist_ok=False)
    (rec / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    for n, text in reports.items():
        (rec / n).write_text(text)
    print(f"record: {rec}")
    print(json.dumps({"cells": record["synthesis"]["stdcell_count"],
                      "macros": macros, "sta": timing}, indent=2))


if __name__ == "__main__":
    main()
