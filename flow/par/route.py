"""Run the pinned klt place-and-route pipeline with SRAM and antenna repair.

Additional Tcl is part of the stage input hash. Keep klt's routing loop,
checkpoints, exports and measurements intact.
"""
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

import klayout_tools.place_and_route as par
from klayout_tools.cli import main
from klayout_tools.place_and_route_script import _stage_script_lines

RECORD = Path(__file__).parent / "records/20270101T143424Z"


def guide_repair(checkpoint):
    """Name the nets with unusable guides after resuming the archived pass 0.

    The failed resume of that database lists them. Another database has
    other guides, so its own DRT-0218 failures need their own diagnosis.
    """
    archived = json.loads((RECORD / "record.json").read_text())["input_sha256"]
    digest = hashlib.sha256(Path(checkpoint).read_bytes()).hexdigest()
    if digest != archived["flow/build/pass0/route.odb"]:
        return []
    with gzip.open(RECORD / "guide-failure/stdout.log.gz", "rt") as stream:
        nets = sorted(set(re.findall(r"^\[ERROR DRT-0218\] Guide is not connected to design for net (\S+)$",
                                     stream.read(), re.M)))
    if len(nets) != 42 or not all(re.fullmatch(r"[\w.\\\[\]]+", n) for n in nets):
        raise ValueError("Unexpected local guide diagnostics")
    return ["repair_local_guides {" + " ".join("{" + n + "}" for n in nets) + "}"]


def stage_lines(**kwargs):
    lines = _stage_script_lines(**kwargs)
    if kwargs["stage"] != "route":
        return lines

    # Detailed routing can expose more antenna violations. Each repair
    # changes the fanout of the protected net, including on a resumed pass.
    repairs = [i for i, line in enumerate(lines) if line.startswith("repair_antennas ")]
    for i in reversed(repairs):
        lines[i + 1:i + 1] = [
            "balance_diodes",
            "global_route -verbose -critical_nets_percentage 5",
        ]
    # The diagnostic describes the guides of the first repair after pass 0.
    if kwargs["route_from_pass"] == 0:
        lines[repairs[0] + 3:repairs[0] + 3] = guide_repair(kwargs["checkpoint_in"])
    for helper in ("diode_fanout.tcl", "local_guides.tcl"):
        lines[:0] = Path(__file__).with_name(helper).read_text().splitlines()
    if kwargs["route_from_pass"] is not None:
        return lines

    # klt has no request fields for pre-route buffering or antenna repair
    # on global guides. Require the two insertion points at the pinned rev.
    pins, = [i for i, line in enumerate(lines) if line.startswith("set klt_pin_nets ")]
    end = lines.index('puts "KLT_ROUTE_OP_END global_route t=[clock seconds]"')
    lines[end + 2:end + 2] = [
        "repair_antennas sg13g2_antennanp -diode_only -iterations 3 -ratio_margin 45",
        "balance_diodes",
        "check_placement -verbose",
        "global_connect",
    ]
    lines[pins:pins] = Path(__file__).with_name("sram_buffers.tcl").read_text().splitlines()
    return lines


if __name__ == "__main__":
    with patch.object(par, "_stage_script_lines", stage_lines):
        sys.exit(main())
