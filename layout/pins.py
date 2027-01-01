"""Replay klt's post-route stream audit after fill, without rerouting."""
import argparse
import hashlib
import json
from pathlib import Path

from toolchain_pin import BUILD, PDK, check


def run(route):
    from klayout_tools.place_and_route_pin_connectivity import audit_pin_connectivity

    design = route / "npu_top.def"
    gds = route / "npu_top.gds"
    lef = PDK / "libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef"
    pins = audit_pin_connectivity(str(design), str(gds), "npu_top", "sg13g2", str(lef))
    # Preserve the response field consumed by flow/par/gds_power.py.
    # An unresolved pin causes klt to skip its entire net.
    report = {
        "input_sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                         for f in (design, gds, lef)},
        "congestion": {"completeness": {"pin_connectivity": pins}},
    }
    with (route / "pin-audit.json").open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
    print(pins["status"], pins.get("reason", ""))
    routed = pins["workload"].get("routed_signal_net_count")
    unresolved = pins.get("unresolved_nets", [])
    if (not routed or pins.get("open_nets") != [] or pins.get("time_limit_exceeded")
            or pins["checked_net_count"] + len(unresolved) != routed):
        raise SystemExit("Open nets or incomplete audit")
    if unresolved or pins["status"] != "checked":
        raise SystemExit("Unresolved nets require the supplemental terminal check")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route", type=Path, nargs="?", default=BUILD / "par")
    args = parser.parse_args()
    check()
    run(args.route)
