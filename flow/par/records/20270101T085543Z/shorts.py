"""Cross-check the routed supply short markers against Metal2 in this GDS."""
import gzip
import re
from decimal import Decimal
from pathlib import Path

import klayout.db as db

ROUTE = Path(__file__).resolve().parent.parent / "20270101T083330Z"


def main():
    # Read only Metal2 drawing, as mapped by sg13g2.map at the recorded pin.
    layers = db.LayerMap()
    layers.map(db.LayerInfo(10, 0), 0)
    options = db.LoadLayoutOptions()
    options.set_layer_map(layers, False)
    layout = db.Layout()
    layout.read(str(ROUTE / "npu_top.gds.gz"), options)
    top = layout.top_cell()
    if top.name != "npu_top" or abs(layout.dbu - 0.001) > 1e-9:
        raise ValueError("Unexpected top cell or database unit")

    with gzip.open(ROUTE / "npu_top_route_drc.rpt.gz", "rt") as stream:
        markers = stream.read().split("violation type: ")[1:]
    hits = 0
    for index, marker in enumerate(markers, 1):
        kind, sources, bounds = marker.splitlines()
        if kind != "Short" or not {"net:VDD", "net:VSS"}.intersection(sources.split()):
            continue
        if not bounds.endswith("on Layer Metal2"):
            raise ValueError(f"Marker {index} is on another layer")
        coords = re.findall(r"[-\d]+\.\d+", bounds)
        window = db.Box(*(int(Decimal(n) * 1000) for n in coords))
        local = top.begin_shapes_rec_touching(layout.layer(10, 0), window)
        boxes = {p.bbox() for p in db.Region(local).each() if p.is_box()}
        # Keep separate polygons. The Via1 and Via2 enclosures coincide.
        rails = [b for b in boxes if b.width() == 1020 and b.height() == 290]
        wires = [b for b in boxes if b.width() == 200 and b.height() > 290]
        overlaps = [(a, b) for a in rails for b in wires if (a & b & window) == window]
        if len(overlaps) != 1:
            raise ValueError(f"Cannot resolve the shapes at marker {index}")
        rail, wire = overlaps[0]
        print(index, *sources.split()[1:], "via pad", rail, "wire", wire, "overlap", rail & wire)
        hits += 1
    if hits != 9:
        raise ValueError(f"Expected nine markers in this checkpoint, found {hits}")


if __name__ == "__main__":
    main()
