"""Extend NWell along each cut row flagged by NW.d, on a copy of the filled GDS."""
import argparse
import hashlib
import json
from pathlib import Path

from klayout import db

import well_ties

RECORDS = Path(__file__).resolve().parents[1] / "flow/par/records"
FILLED = RECORDS / "20270101T191111Z"
MARKERS = RECORDS / "20270101T235330Z/drc/maximal/report.lyrdb.gz"
NWELL = (31, 0)
# Front-end layers that must stay clear of the added NWell: Activ, GatPoly
# and their fill, nBuLay and PWell:block.
FRONT_END = {"Activ": (1, 0), "Activ:filler": (1, 22), "GatPoly": (5, 0),
             "GatPoly:filler": (5, 22), "nBuLay": (32, 0), "PWell:block": (46, 21)}
CLEAR_NM = 1000


def ends(markers, dbu):
    """Return (x, y, tie side, open side) in database units for every marker.

    The tie side is +1 when the n-well tie lies above the NWell corner. The
    open side is +1 when the row without a neighbour runs towards +x.
    """
    found = []
    for cell, well_edge, activ_edge in markers:
        tie_y = activ_edge[0][1]
        if activ_edge[1][1] != tie_y or well_edge[0][0] != well_edge[1][0]:
            raise ValueError(f"{cell}: expected a vertical NWell edge below a horizontal tie edge")
        corner = min(well_edge, key=lambda point: abs(point[1] - tie_y))
        far = max(activ_edge, key=lambda point: abs(point[0] - corner[0]))
        found.append((round(corner[0] / dbu), round(corner[1] / dbu),
                      1 if tie_y > corner[1] else -1, 1 if far[0] > corner[0] else -1,
                      round(abs(tie_y - corner[1]) / dbu)))
    return sorted(found, key=lambda end: (end[1], end[0]))


def strips(found, limit):
    """Pair each left end with the next right end of the same row edge."""
    boxes = []
    if len(found) % 2:
        raise ValueError("Unpaired row end")
    for left, right in zip(found[::2], found[1::2]):
        (x1, y, tie, open1, gap), (x2, y2, tie2, open2, gap2) = left, right
        if (y, tie, gap) != (y2, tie2, gap2) or (open1, open2) != (1, -1) or not 0 < gap < limit:
            raise ValueError(f"Row ends {left} and {right} do not face each other")
        step = limit - gap
        boxes.append(db.Box(x1, y - step, x2, y) if tie > 0 else db.Box(x1, y, x2, y + step))
    return boxes


def merged(top, layer, box):
    return db.Region(top.begin_shapes_rec_overlapping(top.layout().layer(*layer), box)).merged()


def attach(top, box, tie):
    """Refuse a strip that overlaps NWell, leaves a gap or nears other front-end shapes."""
    well = merged(top, NWELL, box.enlarged(CLEAR_NM, CLEAR_NM))
    strip = db.Region(box)
    # One database unit of existing NWell must run along the whole tie side.
    seam = db.Box(box.left, box.top, box.right, box.top + 1) if tie > 0 else \
        db.Box(box.left, box.bottom - 1, box.right, box.bottom)
    if not (strip & well).is_empty() or not (db.Region(seam) - well).is_empty():
        raise ValueError(f"{box} does not continue one straight NWell edge")
    halo = db.Region(box.enlarged(CLEAR_NM, CLEAR_NM)) - well
    near = {name: (merged(top, layer, box.enlarged(CLEAR_NM, CLEAR_NM)) & halo).count()
            for name, layer in FRONT_END.items()}
    if any(near.values()):
        raise ValueError(f"{box} is within {CLEAR_NM} nm of {near}")


def violations(top, found, limit):
    """Count NWell to N+Activ separations below the limit around each row end."""
    counts = []
    for x, y, *_ in found:
        window = db.Box(x - 3000, y - 3000, x + 3000, y + 3000)
        well = merged(top, NWELL, window)
        nactiv = (merged(top, well_ties.LAYERS["Activ"], window)
                  - merged(top, well_ties.LAYERS["pSD"], window)
                  - merged(top, well_ties.LAYERS["ThickGateOx"], window))
        # Like the deck, compare perpendicular edges too (angle limit 180).
        # Without shielding this reproduces each deck marker's edge pair.
        pairs = well.separation_check(nactiv, limit, whole_edges=False, metrics=db.Metrics.Euclidian,
                                      ignore_angle=180, shielded=False)
        inside = db.Box(x - 1000, y - 1000, x + 1000, y + 1000)
        counts.append(sum(1 for pair in pairs.each() if inside.contains(pair.bbox().center())))
    return counts


def patch(layout, markers):
    top = layout.top_cell()
    limit = round(well_ties.LIMIT_UM / layout.dbu)
    found = ends(markers, layout.dbu)
    if any(cell != top.name for cell, *_ in markers):
        raise ValueError("Only top-level markers are patched")
    boxes = strips(found, limit)
    before = violations(top, found, limit)
    for box, end in zip(boxes, found[::2]):
        attach(top, box, end[2])
    shapes = top.shapes(layout.layer(*NWELL))
    for box in boxes:
        shapes.insert(box)
    return found, boxes, before, violations(top, found, limit)


def readback(source, gds, boxes):
    """Remove exactly the added boxes and require the original layout."""
    layout = db.Layout()
    layout.read(str(gds))
    shapes = layout.top_cell().shapes(layout.layer(*NWELL))
    added = sorted((s for s in shapes.each() if s.is_box()), key=lambda s: str(s.box))
    if [s.box for s in added] != sorted(boxes, key=str) or shapes.size() != len(boxes):
        raise ValueError("Top-level NWell differs from the added strips")
    shapes.clear()
    original = db.Layout()
    original.read(str(source))
    if not db.LayoutDiff().compare(original.top_cell(), layout.top_cell(), 0, 0):
        raise ValueError("Layout differs outside the added NWell")


def sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="uncompressed filled GDS")
    parser.add_argument("out", type=Path, help="new directory for npu_top.gds and patch.json")
    parser.add_argument("--markers", type=Path, default=MARKERS)
    args = parser.parse_args()
    expected = json.loads((FILLED / "record.json").read_text())["exports"]["npu_top.gds"]
    if sha256(args.source) != expected:
        raise SystemExit("Expected the filled GDS of " + FILLED.name)
    markers = well_ties.markers(args.markers)
    layout = db.Layout()
    layout.read(str(args.source))
    if layout.top_cell().shapes(layout.layer(*NWELL)).size():
        raise SystemExit("Unexpected top-level NWell in the source")
    found, boxes, before, after = patch(layout, markers)
    if any(after) or not all(before):
        raise SystemExit(f"Separation counts before {before}, after {after}")
    args.out.mkdir()
    gds = args.out / "npu_top.gds"
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(gds), options)
    dbu = layout.dbu
    del layout

    def um(*values):
        return [round(v * dbu, 6) for v in values]

    readback(args.source, gds, boxes)
    report = {
        "rule": well_ties.RULE, "limit_um": well_ties.LIMIT_UM,
        "source_sha256": expected, "markers_sha256": sha256(args.markers),
        "gds_sha256": sha256(gds), "layer": list(NWELL), "cell": "npu_top",
        "row_ends_um": [um(x, y) for x, y, *_ in found],
        "strips_um": [um(b.left, b.bottom, b.right, b.top) for b in boxes],
        "added_area_um2": round(sum(b.area() for b in boxes) * dbu * dbu, 6),
        "clearance_checked_um": um(CLEAR_NM)[0], "clearance_layers": sorted(FRONT_END),
        "separations_below_limit": {"before": before, "after": after},
        "readback": "identical to the source after removing the strips",
    }
    (args.out / "patch.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
