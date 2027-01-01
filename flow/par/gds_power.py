"""Find signal wires on either extracted supply island in klt's merged GDS.

Usage: python flow/par/gds_power.py npu_top.def[.gz] npu_top.gds[.gz] [--pins REQUEST RESPONSE]
"""
import argparse
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import klayout.db as db

# Drawing layers in libs.tech/klayout/tech/sg13g2.map, from Metal1 to
# TopMetal2 with the cut between each pair. Use geometry for connectivity.
STACK = (8, 19, 10, 29, 30, 49, 50, 66, 67, 125, 126, 133, 134)
RAILS = {"VDD", "VSS"}


def signal_names(path):
    # OpenROAD writes each NETS entry on a fresh line. klt unescapes
    # brackets in the property attached to each wire, including pin stubs.
    names = set()
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as stream:
        header = next(line for line in stream if line.startswith("NETS "))
        count = int(header.split()[1])
        for line in stream:
            if line.startswith("END NETS"):
                break
            if line.lstrip().startswith("- "):
                names.add(line.split()[1].replace("\\", ""))
        else:
            raise ValueError("Incomplete DEF NETS section")
    if not count or len(names) != count or RAILS & names:
        raise ValueError("Unexpected DEF signal inventory")
    return names


def sram_access(layout, graph, stack, request, response):
    """Match klt's unresolved SRAM terminals to the physical nets of their wires."""
    top = layout.top_cell()
    master = layout.cell("RM_IHPSG13_2P_1024x32_c2_bm_bist")
    # The GDS uses <bit> where the DEF uses [bit]. Anchor each probe on
    # the actual Metal2 label in the master, transformed into block space.
    labels = {}
    for shape in master.shapes(layout.layer(10, 25)).each():
        if shape.is_text():
            text = shape.text
            name = text.string.replace("<", "[").replace(">", "]")
            if name in labels:
                raise ValueError(f"Ambiguous SRAM label {name}")
            labels[name] = db.Point(text.x, text.y)
    instances = [i.trans for i in top.each_inst() if i.cell == master]
    transforms = {}
    for macro in request["macros"]:
        x = round(macro["x_um"] / layout.dbu)
        mirror = macro["orientation"] == "MX"
        transform, = [t for t in instances if t.disp.x == x and t.is_mirror() == mirror]
        transforms[macro["instance"].replace("\\", "")] = transform

    def island(layer, point):
        net = graph.probe_net(layer, point)
        if net is None:
            raise ValueError(f"No conductor at {point}")
        return net.circuit().name, net.cluster_id

    audit = response["congestion"]["completeness"]["pin_connectivity"]
    if audit["open_nets"]:
        raise ValueError("The stream audit found open nets")
    intended = {n["net"]: n["pins"] for n in audit["unresolved_nets"]}
    if len(intended) != len(audit["unresolved_nets"]):
        raise ValueError("Repeated entry in the unresolved net list")
    wires = defaultdict(set)
    for number, metal in zip(STACK[::2], stack[::2]):
        for shape in top.shapes(layout.layer(number, 0)).each():
            name = shape.property(1)
            if name in intended:
                point = next(shape.path.each_point()) if shape.is_path() else shape.bbox().center()
                wires[name].add(island(metal, point))
    matched = Counter()
    for name, pins in intended.items():
        for pin in pins:
            inst, port = pin["instance"], pin["pin"]
            point = transforms[inst] * labels[port]
            if wires[name] != {island(stack[2], point)}:
                raise ValueError(f"Disconnected signal {name} at {inst}/{port}")
            matched[inst] += 1
    if len(set().union(*wires.values())) != len(intended):
        raise ValueError("SRAM signals share a conductor")
    return {"nets": len(intended), "pins_per_instance": dict(matched)}


def audit(layout, expected, pins=None):
    top = layout.top_cell()
    if top.name != "npu_top":
        raise ValueError("Unexpected GDS top")
    graph = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, top, []))
    stack = []
    for number in STACK:
        layer = graph.make_polygon_layer(layout.layer(number, 0), str(number))
        if layer.is_empty():
            raise ValueError(f"Empty GDS layer {number}/0")
        graph.connect(layer)
        if stack:
            graph.connect(stack[-1], layer)
        stack.append(layer)
    graph.extract_netlist()

    # Probe TopMetal2 supply terminals. Do not join shapes by name.
    nets = {}
    for label in top.shapes(layout.layer(134, 25)).each():
        if label.is_text() and label.text.string in RAILS:
            name = label.text.string
            net = graph.probe_net(stack[-1], db.Point(label.text.x, label.text.y))
            if net is None or name in nets:
                raise ValueError(f"Missing or ambiguous {name} terminal")
            nets[name] = net
    if nets.keys() != RAILS or nets["VDD"].cluster_id == nets["VSS"].cluster_id:
        raise ValueError("Missing or shorted supply terminals")

    seen = set()
    shorts = {name: set() for name in nets}
    layers = {}
    for number, metal in zip(STACK[::2], stack[::2]):
        # Via pads and cell metal are below the top cell. Include them
        # recursively in the extracted islands. Compare each unmerged
        # top-level wire with those islands, including edge touches.
        shapes = top.shapes(layout.layer(number, 0))
        wires = db.Region(shapes)
        wires.merged_semantics = False
        touching = {}
        counts = {"wires": wires.size()}
        for name, net in nets.items():
            island = graph.shapes_of_net(net, metal, True)
            if island.is_empty():
                raise ValueError(f"{name} absent from {number}/0")
            counts[name] = island.size()
            touching[name] = {p.bbox() for p in wires.interacting(island).each()}
        for shape in shapes.each():
            wire = shape.property(1)
            if not wire:
                raise ValueError(f"Untagged wire on {number}/0")
            seen.add(wire)
            for name, boxes in touching.items():
                touches = shape.bbox() in boxes
                if wire == name and not touches:
                    raise ValueError(f"Disconnected {name} wire on {number}/0")
                if wire != name and touches:
                    shorts[name].add(wire)
        layers[number] = counts
    if seen != expected | RAILS:
        raise ValueError(f"DEF/GDS inventory mismatch: {sorted(seen ^ (expected | RAILS))[:10]}")
    result = {
        "signal_nets": len(expected),
        "layers": layers,
        "signal_shorts": {name: sorted(names) for name, names in shorts.items()},
        "passed": not any(shorts.values()),
    }
    if pins is not None:
        result["sram_access"] = sram_access(layout, graph, stack, *pins)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("routed_def", type=Path)
    parser.add_argument("gds")
    parser.add_argument("--pins", type=Path, nargs=2, metavar=("REQUEST", "RESPONSE"),
                        help="also probe the unresolved SRAM signals in a klt run")
    args = parser.parse_args()
    pins = None
    if args.pins:
        pins = []
        for path in args.pins:
            with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as stream:
                pins.append(json.load(stream))
    layout = db.Layout()
    layout.read(args.gds)
    result = audit(layout, signal_names(args.routed_def), pins)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["passed"] else 1)
