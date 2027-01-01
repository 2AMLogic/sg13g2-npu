"""Add SG13G2 datatype 22 fill to a copy of the four-bank #15 route."""
import argparse
import hashlib
import json
from pathlib import Path

from klayout import db
from toolchain_pin import BUILD, HERE, check

ROUTE = HERE.parent / "flow/par/records/20270101T143424Z"
METALS = {8: "Metal1", 10: "Metal2", 30: "Metal3", 50: "Metal4", 67: "Metal5",
          126: "TopMetal1", 134: "TopMetal2"}

# Dimensions and pitches in nm. Use the row pitch on Metal1 to fit
# between supply rails. Metal2 and Metal3 need variable-sized rectangles.
PATTERNS = {
    1: ((2000, 2000), (2460, 2460), (1500, 1500)),
    8: ((2800, 2200), (3800, 3780), (1000, 790)),
    50: ((2800, 2800), (3600, 3600), (1000, 1000)),
    67: ((3200, 3200), (4750, 4750), (1000, 1000)),
    126: ((9000, 9000), (13600, 13600), (1000, 1000)),
    134: ((9000, 9000), (13600, 13600), (1000, 1000)),
}


def clipped_boxes(die, available):
    """Fit one rectangle per connected piece of each 5 µm tile."""
    tiles = db.Region()
    for x in range(0, die.width(), 5610):
        for y in range(0, die.height(), 5610):
            tiles.insert(db.Box(x, y, x + 5000, y + 5000))
    # Drop narrow fragments, then try both cut directions around wires.
    pieces = (available & tiles).sized(-510).sized(510).merged()
    boxes = db.Region()
    for poly in pieces.each():
        choices = (q.bbox() for mode in (db.Polygon.TD_htrapezoids, db.Polygon.TD_vtrapezoids)
                   for q in poly.decompose_trapezoids(mode) if q.is_box())
        best = max((b for b in choices if min(b.height(), b.width()) >= 1010),
                   key=lambda b: b.area(), default=None)
        if best:
            boxes.insert(best)
    # Pieces of one tile can be closer to one another than adjacent tiles.
    boxes = boxes.not_interacting(boxes.space_check(610).polygons())
    if not boxes.space_check(610).is_empty() or not (boxes - available).is_empty():
        raise ValueError("Invalid fill spacing or exclusion")
    return boxes


def place(layout, layer, available):
    top = layout.top_cell()
    index = layout.layer(layer, 22)
    if layer in (10, 30):
        top.shapes(index).insert(clipped_boxes(top.bbox(), available))
        return
    (w, h), (dx, dy), origin = PATTERNS[layer]
    cell = layout.create_cell(f"FILL_{layer}")
    box = db.Box(0, 0, w, h)
    cell.shapes(index).insert(box)
    top.fill_region(available, cell.cell_index(), box,
                    db.Vector(dx, 0), db.Vector(0, dy), db.Point(*origin))


def fill(layout):
    top = layout.top_cell()
    die = top.bbox()
    if top.name != "npu_top" or layout.dbu != 0.001 or die != db.Box(0, 0, 1800000, 1700000):
        raise ValueError("Unexpected top, units or die outline")
    blocks, cells = db.Region(), db.Region()
    for inst in top.each_inst():
        if inst.cell.name.startswith("RM_"):
            blocks.insert(inst.bbox())
        if inst.cell.name.startswith("sg13g2_"):
            cells.insert(inst.bbox())
    if blocks.count() != 4:
        raise ValueError("Expected four SRAMs")
    # No EdgeSeal at block level. Keep Activ entirely outside cells.
    place(layout, 1, db.Region(die.enlarged(-1500)) - (cells.merged() + blocks).sized(1200))
    for layer in METALS:
        clearance = 3100 if layer >= 126 else 440
        shapes = top.begin_shapes_rec(layout.layer(layer, 0))
        # On the three lowest levels block the whole macro. Above that,
        # exclude actual conductors, including the macro's Metal4 pins.
        if layer in (8, 10, 30):
            shapes.unselect_cells("RM_*")
            metal = db.Region(shapes) + blocks
        else:
            metal = db.Region(shapes)
        available = db.Region(die.enlarged(-clearance)) - metal.sized(clearance)
        place(layout, layer, available)


def export(source, gds, out):
    """Read back FILLS and check that every original shape and instance survived."""
    layout = db.Layout()
    layout.read(str(gds))
    for layer, name in METALS.items():
        shapes = layout.top_cell().begin_shapes_rec(layout.layer(layer, 22))
        boxes = db.Region(shapes)
        if (boxes.is_empty() or not boxes.non_rectangles().is_empty()
                or not boxes.grid_check(5, 5).is_empty()):
            raise ValueError(f"Missing, nonrectangular or off-grid {name} fill")
        for shape in boxes.each():
            box = shape.bbox()
            print(name, box.left, box.bottom, box.right, box.top, file=out)
    for layer in (1, *METALS):
        layout.delete_layer(layout.find_layer(layer, 22))
    for layer in PATTERNS:
        cell = layout.cell(f"FILL_{layer}")
        if not cell.is_empty():
            raise ValueError(f"Unexpected geometry in {cell.name}")
        layout.delete_cell(cell.cell_index())
    original = db.Layout()
    original.read(str(source))
    if not db.LayoutDiff().compare(original.top_cell(), layout.top_cell(), 0, 0):
        raise ValueError("Layout differs outside fill")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    check()
    source = BUILD / "par/npu_top.gds"
    hashes = json.loads((ROUTE / "record.json").read_text())["uncompressed_sha256"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != hashes["npu_top.gds.gz"]:
        raise SystemExit("Expected the unmodified #15 GDS")
    args.out.mkdir()
    gds = args.out / "npu_top.gds"
    layout = db.Layout()
    layout.read(str(source))
    fill(layout)
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(gds), options)
    del layout
    with (args.out / "metal.txt").open("x") as stream:
        export(source, gds, stream)
