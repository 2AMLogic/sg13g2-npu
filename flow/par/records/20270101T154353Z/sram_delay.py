"""Interpolate slow CLK-to-DOUT delay at the failing path's slew and load.

Usage: python3 -I sram_delay.py LIBERTY...  (pinned IHP SRAM .lib files)
"""
import json
import re
import sys
from bisect import bisect_right
from pathlib import Path

SLEW_NS, LOAD_PF = 0.127239, 0.006794  # bank 3 A_CLK slew, A_DOUT[28] load
CLOCK_TO_OUTPUT_NS, SLACK_NS = 7.474858, -2.038569  # timing/slow.log.gz


def numbers(name, text):
    return [float(x) for x in re.search(name + r"\s*\(([^)]*)\)", text)[1]
            .replace('"', " ").replace("\\", " ").replace(",", " ").split()]


def step(axis, value):
    i = bisect_right(axis, value) - 1
    return i, (value - axis[i]) / (axis[i + 1] - axis[i])


results = {"required_clock_to_output_ns": round(CLOCK_TO_OUTPUT_NS + SLACK_NS, 6)}
for path in map(Path, sys.argv[1:]):
    text = path.read_text()
    text = text[re.search(r'(bus|pin)\s*\(\s*"?A_DOUT', text).start():]
    delay, tables = {}, []
    for edge in ("cell_rise", "cell_fall"):
        table = text[text.index(edge):]
        slews, loads = numbers("index_1", table), numbers("index_2", table)
        values = numbers("values", table)
        assert len(values) == len(slews) * len(loads)
        (i, f), (j, g) = step(slews, SLEW_NS), step(loads, LOAD_PF)
        at = lambda r, c: values[r * len(loads) + c]
        delay[edge] = round((1 - f) * ((1 - g) * at(i, j) + g * at(i, j + 1))
                            + f * ((1 - g) * at(i + 1, j) + g * at(i + 1, j + 1)), 6)
        tables += values
    results[path.name] = dict(
        delay, table_min=min(tables), table_max=max(tables),
        estimated_slack_ns=round(SLACK_NS + CLOCK_TO_OUTPUT_NS - delay["cell_rise"], 6))
print(json.dumps(results, indent=2))
