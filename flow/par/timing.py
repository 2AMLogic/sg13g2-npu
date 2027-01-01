"""Extract nominal wire RC once, then run and audit all three Liberty pairs."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "flow/build/timing"


def summarize(log, period=10):
    def value(pattern):
        match, = re.findall("^" + pattern + r" ([-.\d]+)$", log, re.M)
        return float(match)

    # The low address bits have no receivers (word addressing). Reject
    # any other missing annotation, including partial SPEF coverage.
    if not re.search(r"^Found (?:0 unannotated drivers\.\n|2 unannotated drivers\.\n"
                     r" wb_adr_i\[0\]\n wb_adr_i\[1\]\n)"
                     r"Found 0 partially unannotated drivers\.$", log, re.M):
        raise ValueError("Missing or incomplete SPEF annotation")
    sinks = set(re.findall(r"^Sink (.+)$", log, re.M))
    clocks = re.findall(
        r"^Sink (.+)\n\(clk \^\) r ([\d.]+):([\d.]+) f ---:---\n"
        r"\(clk v\) r ---:--- f ([\d.]+):([\d.]+)$", log, re.M)
    # Data and clock delays must be present on *both* edges. The unrouted
    # ideal-clock control reads exactly 0 and half the period.
    reached = {name for name, r1, r2, f1, f2 in clocks
               if min(float(r1), float(r2)) > 0 and min(float(f1), float(f2)) > period / 2}
    # OpenSTA emits no body when a limit has no violations. Split at
    # headings before counting so an empty section stays empty.
    sections = re.split(r"^Check (\w+)\n", log, flags=re.M)
    if sections[1::2] != ["max_slew", "max_capacitance", "max_fanout", "min_pulse_width"]:
        raise ValueError("Missing or out-of-order electrical checks")
    checks = {kind: body.count("(VIOLATED)")
              for kind, body in zip(sections[1::2], sections[2::2])}
    widths = re.findall(r"^(\S+) \((high|low)\)\s+([\d.]+)\s+", log, re.M)
    macro = {name for name in sinks if name.endswith(("/A_CLK", "/B_CLK"))}
    high = {name for name, edge, _ in widths if edge == "high"}
    low = {name for name, edge, _ in widths if edge == "low"}
    if (not sinks or len(sinks) != value("Clock sinks:") or len(macro) != 8
            or sinks != high or low != sinks - macro):
        raise ValueError("Clock sink or pulse-width coverage is incomplete")
    if "Timing reports complete for slow" in log:
        if any(float(limit) != 0.4 for pin, _, limit in widths if pin in macro):
            raise ValueError("Unexpected slow SRAM pulse-width limit")
    return {
        "setup_slack_ns": value("worst slack max"),
        "setup_tns_ns": value("tns max"),
        "hold_slack_ns": value("worst slack min"),
        "hold_tns_ns": value("tns min"),
        "clock_pins": len(sinks),
        "sram_clock_pins": sorted(macro),
        "missing_propagation": sorted(sinks - reached),
        "pulse_checks": {"high": len(high), "low": len(low)},
        "violations": checks,
    }


def sweep(out, period):
    out.mkdir()
    for corner in ("slow", "typ", "fast"):
        path = out / f"{corner}.log"
        with path.open("x") as fp:
            subprocess.run(["openroad", "-no_init", "-exit", "flow/par/sta.tcl"],
                           cwd=ROOT, env=dict(os.environ, CORNER=corner, PERIOD_NS=str(period),
                                              STA_OUT=str(out)),
                           stdout=fp, stderr=subprocess.STDOUT, check=True)
        log = path.read_text()
        if (f"Timing reports complete for {corner}" not in log or "[ERROR" in log
                or f"Propagated period: {period} ns" not in log):
            raise RuntimeError(f"incomplete {path}")
    reports = {corner: summarize((out / f"{corner}.log").read_text(), period)
               for corner in ("slow", "typ", "fast")}
    (out / "summary.json").write_text(json.dumps(reports, indent=2) + "\n")
    for name, result in reports.items():
        print(period, "ns", name, result["setup_slack_ns"], result["hold_slack_ns"], result["violations"])
    return all(min(r["setup_slack_ns"], r["hold_slack_ns"]) >= 0
               and not (r["setup_tns_ns"] or r["hold_tns_ns"] or r["missing_propagation"]
                        or any(r["violations"].values())) for r in reports.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--also-50mhz", action="store_true",
                        help="repeat STA at 20 ns on the same SPEF, retaining the 100 MHz gate")
    args = parser.parse_args()
    met = sweep(OUT, 10)
    if args.also_50mhz and not sweep(OUT.with_name("timing-50"), 20):
        raise SystemExit("50 MHz checks failed")
    if not met:
        raise SystemExit("100 MHz timing target missed")


if __name__ == "__main__":
    main()
