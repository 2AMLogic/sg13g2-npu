"""Measure the block outline of a merged GDS and check it against the DEF die."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from klayout import db

OUTLINE = (189, 4)
SRAM = "RM_IHPSG13_2P_1024x32_c2_bm_bist"
DIEAREA = re.compile(r"^DIEAREA \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \) ;$", re.M)
DBU_PER_UM = re.compile(r"^UNITS DISTANCE MICRONS (\d+) ;$", re.M)


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def outline(cell):
    """Return the only outline box drawn in the cell itself, in µm."""
    shapes = list(cell.shapes(cell.layout().layer(*OUTLINE)).each())
    if len(shapes) != 1 or not shapes[0].is_box():
        raise ValueError(f"{cell.name} does not have exactly one outline box")
    return shapes[0].dbox


def die(text):
    """Return the DEF die area in µm."""
    (corners,), (units,) = DIEAREA.findall(text), DBU_PER_UM.findall(text)
    return db.DBox(*(int(value) / int(units) for value in corners))


def measure(layout, def_text, sram=SRAM, banks=4):
    """Refuse an outline that differs from the DEF die or that leaves layout outside."""
    top = layout.top_cell()
    box = outline(top)
    if box != die(def_text):
        raise ValueError(f"GDS outline {box} is not the DEF die area {die(def_text)}")
    if top.dbbox() != box:
        raise ValueError(f"Layout extends to {top.dbbox()}, outside or short of outline {box}")
    macro = layout.cell(sram)
    placed = sum(inst.cell_index == macro.cell_index() for inst in top.each_inst()) if macro else 0
    if placed != banks:
        raise ValueError(f"{placed} SRAM placements, expected {banks}")
    return {"outline_um": [box.left, box.bottom, box.right, box.top],
            "width_um": box.width(), "height_um": box.height(),
            "area_um2": round(box.area(), 6), "area_mm2": round(box.area() / 1e6, 6),
            "sram_placements": placed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("def_file", metavar="def", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    layout = db.Layout()
    layout.read(str(args.gds))
    report = {"gds_sha256": sha256(args.gds), "def_sha256": sha256(args.def_file), "top": layout.top_cell().name,
              "outline_layer": list(OUTLINE), "klayout_python": db.__version__}
    report.update(measure(layout, args.def_file.read_text()))
    with args.output.open("x") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
