"""Run the pinned M2.c1 rule alone, deep and flat, and measure the flagged vias.

python layout/m2c1.py OUT NAME=GDS[:TOPCELL] ...

A single rule is a diagnostic. Only the complete maximal deck gives a verdict.
"""
import argparse
import hashlib
import json
import subprocess
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from toolchain_pin import PDK

DECK = PDK / "libs.tech/klayout/tech/drc/rule_decks/sg13g2_maximal.drc"
DECK_SHA256 = "9516612355c2d96aaffd15281727816b52cda43beffbcc54df42488aaac812db"
# Mode setup, the two layer helpers, the six layers and the rule itself.
LINES = ((101, 108), (115, 115), (350, 350), (1033, 1042), (1440, 1445), (1468, 1468), (1476, 1476),
         (1478, 1478), (1495, 1495), (1570, 1570), (1599, 1599), (1677, 1677), (2330, 2335))
HEAD = 'if $topcell\n  source($input, $topcell)\nelse\n  source($input)\nend\nreport("M2.c1", $report)\nthreads(2)\n'
DECODER = "RM_IHPSG13_2P_ROWDEC8"
VIA = "M2_M1_CDNS_7564820881140"
LIMIT_NM = 50
METAL2, VIA1 = (10, 0), (19, 0)


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rule():
    """Cut the rule and what it needs from the pinned deck."""
    if sha256(DECK) != DECK_SHA256:
        raise SystemExit(f"Expected the pinned maximal deck at {DECK}")
    lines = DECK.read_text().splitlines()
    body = [line for first, last in LINES for line in lines[first - 1:last]]
    if 'output("M2.c1"' not in body[-1]:
        raise SystemExit("The excerpt does not end with the M2.c1 rule")
    return HEAD + "\n".join(body) + "\n"


def markers(database):
    root = ET.parse(database).getroot()
    return dict(sorted(Counter(item.findtext("cell") for item in root.iterfind("items/item")).items()))


def run(deck, out, name, gds, top, mode):
    report = out / f"{name}-{mode}.lyrdb"
    cmd = ["klayout", "-b", "-r", str(deck), "-rd", f"input={gds}", "-rd", f"report={report}",
           "-rd", f"run_mode={mode}"] + (["-rd", f"topcell={top}"] if top else [])
    start = time.monotonic()
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if done.returncode or not report.exists():
        raise SystemExit(f"{name} {mode}: exit {done.returncode}\n{done.stderr[-2000:]}")
    found = markers(report)
    return {"markers": sum(found.values()), "by_cell": found, "seconds": round(time.monotonic() - start, 1),
            "report": report.name, "report_sha256": sha256(report)}


def sides(metal, via):
    """Enclosure of a via box by merged Metal2 on its four sides, in nm, capped at 1 µm."""
    from klayout import db
    reach, found = 1000, {}
    probes = {"left": db.Box(via.left - reach, via.bottom, via.left, via.top),
              "right": db.Box(via.right, via.bottom, via.right + reach, via.top),
              "bottom": db.Box(via.left, via.bottom - reach, via.right, via.bottom),
              "top": db.Box(via.left, via.top, via.right, via.top + reach)}
    for side, probe in probes.items():
        gaps = db.Region(probe) - metal
        if gaps.is_empty():
            found[side] = reach
            continue
        box = gaps.bbox()
        found[side] = {"left": via.left - box.right, "right": box.left - via.right,
                       "bottom": via.bottom - box.top, "top": box.bottom - via.top}[side]
    return found


def allowed(enclosure):
    """The rule's filter: short on one side, or on two opposite sides."""
    short = {side for side, value in enclosure.items() if value < LIMIT_NM}
    return len(short) <= 1 or short in ({"left", "right"}, {"bottom", "top"})


def measure(gds, top):
    """Measure every Via1 of the doubled via cell that the deck flagged, in each decoder placement."""
    from klayout import db
    layout = db.Layout()
    layout.read(str(gds))
    root = layout.cell(top) if top else layout.top_cell()
    decoder, via = layout.cell(DECODER), layout.cell(VIA)
    # The flagged cell sits twice at one place: in the decoder and in its DEC04 child.
    spots = Counter()
    search = db.RecursiveInstanceIterator(layout, decoder)
    search.targets = [via.cell_index()]
    while not search.at_end():
        spots[str((search.trans() * search.current_inst_element().inst().trans).disp)] += 1
        search.next()
    doubled = sorted(spot for spot, count in spots.items() if count > 1)
    results = []
    placements = db.RecursiveInstanceIterator(layout, root)
    placements.targets = [decoder.cell_index()]
    while not placements.at_end():
        trans = placements.trans() * placements.current_inst_element().inst().trans
        for spot in doubled:
            x, y = (int(v) for v in spot.split(","))
            for shape in via.shapes(layout.layer(*VIA1)).each():
                cut = shape.box.moved(x, y).transformed(trans)
                window = cut.enlarged(1500, 1500)
                metal = db.Region(root.begin_shapes_rec_overlapping(layout.layer(*METAL2), window)).merged()
                enclosure = sides(metal, cut)
                results.append({"decoder": str(trans), "via1_nm": [cut.left, cut.bottom, cut.right, cut.top],
                                "enclosure_nm": enclosure, "allowed": allowed(enclosure)})
        placements.next()
    return {"doubled_via_cell": VIA, "doubled_at_nm": doubled, "copies": [spots[s] for s in doubled],
            "vias": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("inputs", nargs="+", metavar="NAME=GDS[:TOPCELL]")
    parser.add_argument("--modes", default="deep,flat")
    args = parser.parse_args()
    # KLayout resolves a relative report path against the input's directory.
    args.out = args.out.resolve()
    args.out.mkdir(parents=True)
    deck = args.out / "m2c1.drc"
    deck.write_text(rule())
    version = subprocess.run(["klayout", "-v"], capture_output=True, text=True, check=True).stdout.strip()
    summary = {"rule": "M2.c1", "deck_sha256": DECK_SHA256, "excerpt_sha256": sha256(deck),
               "klayout_native": version, "limit_nm": LIMIT_NM, "inputs": {}}
    for item in args.inputs:
        name, _, source = item.partition("=")
        gds, _, top = source.partition(":")
        gds = Path(gds).resolve()
        entry = {"gds_sha256": sha256(gds), "top": top or None}
        for mode in args.modes.split(","):
            entry[mode] = run(deck, args.out, name, gds, top, mode)
            print(name, mode, entry[mode]["markers"], entry[mode]["by_cell"], flush=True)
        entry["measured"] = measure(gds, top)
        summary["inputs"][name] = entry
        (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
