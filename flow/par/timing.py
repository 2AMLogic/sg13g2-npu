"""Extract nominal wire RC once, then run and audit all three Liberty pairs."""
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "flow/build/timing"


def summarize(log):
    def value(pattern):
        match, = re.findall("^" + pattern + r" ([-.\d]+)$", log, re.M)
        return float(match)

    sinks = set(re.findall(r"^Sink (.+)$", log, re.M))
    clocks = re.findall(
        r"^Sink (.+)\n\(clk \^\) r ([\d.]+):([\d.]+) f ---:---\n"
        r"\(clk v\) r ---:--- f ([\d.]+):([\d.]+)$", log, re.M)
    # Data and clock delays must be present on *both* edges. The unrouted
    # ideal-clock control reads exactly 0 and 5 ns for a 10 ns period.
    reached = {name for name, r1, r2, f1, f2 in clocks
               if min(float(r1), float(r2)) > 0 and min(float(f1), float(f2)) > 5}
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


def main():
    OUT.mkdir()
    for corner in ("slow", "typ", "fast"):
        path = OUT / f"{corner}.log"
        with path.open("x") as fp:
            subprocess.run(["openroad", "-no_init", "-exit", "flow/par/sta.tcl"],
                           cwd=ROOT, env=dict(os.environ, CORNER=corner),
                           stdout=fp, stderr=subprocess.STDOUT, check=True)
        log = path.read_text()
        if f"Timing reports complete for {corner}" not in log or "[ERROR" in log:
            raise RuntimeError(f"incomplete {path}")
    reports = {corner: summarize((OUT / f"{corner}.log").read_text())
               for corner in ("slow", "typ", "fast")}
    (OUT / "summary.json").write_text(json.dumps(reports, indent=2) + "\n")
    for name, result in reports.items():
        print(name, result["setup_slack_ns"], result["hold_slack_ns"], result["violations"])
    if any(min(r["setup_slack_ns"], r["hold_slack_ns"]) < 0
           or r["setup_tns_ns"] or r["hold_tns_ns"] or r["missing_propagation"]
           or any(r["violations"].values()) for r in reports.values()):
        raise SystemExit("100 MHz timing target missed")


if __name__ == "__main__":
    main()
