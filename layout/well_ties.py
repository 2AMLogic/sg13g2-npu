"""Measure NWell and N+Activ geometry at each NW.d marker of a deck database."""
import argparse
import gzip
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

LAYERS = {"Activ": (1, 0), "pSD": (14, 0), "NWell": (31, 0), "ThickGateOx": (44, 0), "SRAM": (25, 0)}
RULE = "NW.d"
LIMIT_UM = 0.31
PAIR = re.compile(r"edge-pair: \((.+?);(.+?)\)/\((.+?);(.+?)\)")


def markers(database, rule=RULE):
    """Return (cell, NWell edge, Activ edge) in µm for every marker of the rule."""
    opener = gzip.open if Path(database).suffix == ".gz" else open
    with opener(database, "rb") as stream:
        root = ET.parse(stream).getroot()
    found = []
    for item in root.iterfind("items/item"):
        if item.findtext("category").strip("'") != rule:
            continue
        points = [tuple(map(float, p.split(","))) for p in PAIR.search(item.findtext("values/value")).groups()]
        found.append((item.findtext("cell"), points[:2], points[2:]))
    return found


def site(top, layers, well_edge, activ_edge, half_um=1.5):
    """Describe one marker from merged geometry in a window around it."""
    from klayout import db
    dbu = top.layout().dbu
    # The end of the NWell edge nearest the N+Activ edge is the well corner.
    corner = min(well_edge, key=lambda point: abs(point[1] - activ_edge[0][1]))
    x, y = (round(v / dbu) for v in corner)
    half = round(half_um / dbu)
    window = db.Box(x - half, y - half, x + half, y + half)
    merged = {name: db.Region(top.begin_shapes_rec_overlapping(layer, window)).merged()
              for name, layer in layers.items()}
    # The deck's N+Activ not inside ThickGateOx: drawn Activ without pSD.
    nactiv = merged["Activ"] - merged["pSD"] - merged["ThickGateOx"]
    (x1, y1), (x2, y2) = ([round(v / dbu) for v in point] for point in activ_edge)
    touching = db.Region(db.Box(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2) + 1))
    strip = nactiv.interacting(touching) & db.Region(window)
    enclosure = [pair.distance() for pair in strip.enclosed_check(merged["NWell"], round(1 / dbu)).each()]
    return {
        "nwell_corner_um": list(corner),
        "nactiv_edge_y_um": activ_edge[0][1],
        "corner_to_nactiv_um": round(abs(activ_edge[0][1] - corner[1]), 6),
        "nactiv_strips": strip.count(),
        "nactiv_area_outside_nwell_um2": (strip - merged["NWell"]).area() * dbu * dbu,
        "min_nwell_enclosure_of_strip_um": round(min(enclosure) * dbu, 6) if enclosure else None,
        "thick_gate_oxide_shapes": merged["ThickGateOx"].count(),
        "sram_marker_shapes": merged["SRAM"].count(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("database", type=Path, help="KLayout marker database, optionally gzipped")
    args = parser.parse_args()
    from klayout import db
    layout = db.Layout()
    layout.read(str(args.gds))
    top = layout.top_cell()
    layers = {name: layout.layer(*pair) for name, pair in LAYERS.items()}
    sites = []
    for cell, well_edge, activ_edge in markers(args.database):
        if cell != top.name:
            raise SystemExit(f"{RULE} marker in {cell}: only top-level markers are measured")
        sites.append(site(top, layers, well_edge, activ_edge))
    sites.sort(key=lambda s: (s["nwell_corner_um"][1], s["nwell_corner_um"][0]))
    print(json.dumps({"rule": RULE, "limit_um": LIMIT_UM, "markers": len(sites), "sites": sites}, indent=2))


if __name__ == "__main__":
    main()
