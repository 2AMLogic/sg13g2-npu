"""Find signal wires on either extracted supply island in klt's merged GDS.

Usage: python flow/par/gds_power.py npu_top.def[.gz] npu_top.gds[.gz] [--pins RESPONSE]

With --pins, also probe every DEF terminal of each signal that klt's
stream audit skipped. klt skips a whole net when it cannot locate one
of its terminals, so the other terminals need the same check.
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
# DEF orientations of the placed rows and macros.
ORIENT = {"N": db.Trans.R0, "S": db.Trans.R180, "FN": db.Trans.M90, "FS": db.Trans.M0}


def read_def(path):
    """Return {instance: (master, x, y, orientation)} and {net: [(instance, pin)]}."""
    # OpenROAD starts each entry on a fresh line and can wrap the terminal
    # list, which ends at the first "+". klt unescapes brackets in the
    # property attached to each wire, including pin stubs.
    entries = {"COMPONENTS": [], "NETS": []}
    counts = {}
    section = None
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as stream:
        for line in stream:
            words = line.replace("\\", "").split()
            if not words:
                continue
            if section is None:
                if words[0] in entries:
                    section = words[0]
                    counts[section] = int(words[1])
            elif words[0] == "END":
                section = None
            elif words[0] == "-":
                entries[section].append(words[1:])
            elif "+" not in entries[section][-1]:
                entries[section][-1] += words
    if section or counts.keys() != entries.keys():
        raise ValueError("Incomplete DEF")
    components = {}
    for name, master, *options in entries["COMPONENTS"]:
        # + PLACED ( x y ) N ;
        x, y, _, orientation = options[options.index("(") + 1:][:4]
        components[name] = (master, int(x), int(y), orientation)
    nets = {}
    for name, *words in entries["NETS"]:
        words = words[:words.index("+")]
        nets[name] = list(zip(words[1::4], words[2::4]))
        if words != [w for pin in nets[name] for w in ("(", *pin, ")")]:
            raise ValueError(f"Unexpected DEF terminals on {name}")
    for section, parsed in (("COMPONENTS", components), ("NETS", nets)):
        if not parsed or len(parsed) != counts[section]:
            raise ValueError(f"Unexpected DEF {section} inventory")
    if RAILS & nets.keys():
        raise ValueError("Unexpected DEF signal inventory")
    return components, nets


def labels(layout, cell):
    """Map each pin name to its (metal index, point) labels in a cell."""
    found = defaultdict(list)
    for index, number in enumerate(STACK[::2]):
        for shape in cell.shapes(layout.layer(number, 25)).each():
            if shape.is_text():
                # The GDS uses <bit> where the DEF uses [bit].
                name = shape.text.string.replace("<", "[").replace(">", "]")
                found[name].append((index, db.Point(shape.text.x, shape.text.y)))
    return found


def skipped_signals(layout, graph, stack, response, components, nets):
    """Compare every DEF terminal of klt's skipped nets to the nets' wires."""
    top = layout.top_cell()
    metals = stack[::2]
    audit = response["congestion"]["completeness"]["pin_connectivity"]
    if audit["open_nets"]:
        raise ValueError("The stream audit found open nets")
    skipped = {n["net"]: {(p["instance"], p["pin"]) for p in n["pins"]}
               for n in audit["unresolved_nets"]}
    if len(skipped) != len(audit["unresolved_nets"]):
        raise ValueError("Repeated entry in the unresolved net list")
    placed = defaultdict(set)
    for instance in top.each_inst():
        placed[instance.cell.name].add(str(instance.trans))
    pins = {None: labels(layout, top)}

    def island(metal, point):
        net = graph.probe_net(metals[metal], point)
        if net is None:
            raise ValueError(f"No conductor at {point}")
        return net.circuit().name, net.cluster_id

    def terminal(instance, pin):
        """Return the islands at a terminal's labels in block coordinates."""
        master, trans = None, db.Trans()
        if instance != "PIN":
            master, x, y, orientation = components[instance]
            # DEF places the corner of the rotated outline (prBoundary).
            rotation = ORIENT[orientation]
            cell = layout.cell(master)
            outline = rotation * cell.bbox(layout.layer(189, 4))
            trans = db.Trans(db.Vector(x - outline.left, y - outline.bottom)) * rotation
            if str(trans) not in placed[master]:
                raise ValueError(f"{instance} is not in the GDS at its DEF location")
            if master not in pins:
                pins[master] = labels(layout, cell)
        if not pins[master][pin]:
            raise ValueError(f"No label for {instance}/{pin}")
        return {island(metal, trans * point) for metal, point in pins[master][pin]}

    wires = defaultdict(set)
    for index, number in enumerate(STACK[::2]):
        for shape in top.shapes(layout.layer(number, 0)).each():
            name = shape.property(1)
            if name in skipped:
                point = next(shape.path.each_point()) if shape.is_path() else shape.bbox().center()
                wires[name].add(island(index, point))
    unresolved, probed, disconnected = Counter(), 0, {}
    for name, missing in skipped.items():
        if not missing or not missing <= set(nets[name]):
            raise ValueError(f"klt and DEF terminals differ on {name}")
        unresolved.update(instance for instance, _ in missing)
        probed += len(nets[name])
        # A split wire disconnects all of its terminals.
        bad = [f"{instance}/{pin}" for instance, pin in nets[name]
               if len(wires[name]) != 1 or terminal(instance, pin) != wires[name]]
        if bad:
            disconnected[name] = bad
    if len(set().union(*wires.values())) != sum(map(len, wires.values())):
        raise ValueError("Skipped signals share a conductor")
    return {"nets": len(skipped), "terminals": probed,
            "unresolved_per_instance": dict(unresolved), "disconnected": disconnected}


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
        result["skipped_signals"] = skipped_signals(layout, graph, stack, *pins)
        result["passed"] &= not result["skipped_signals"]["disconnected"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("routed_def", type=Path)
    parser.add_argument("gds")
    parser.add_argument("--pins", type=Path, metavar="RESPONSE",
                        help="also probe all terminals of the signals skipped in a klt run")
    parser.add_argument("--remove-via", nargs=3, metavar=("CELL", "X", "Y"),
                        help="first delete one top-level via in memory (open control)")
    args = parser.parse_args()
    layout = db.Layout()
    layout.read(args.gds)
    if args.remove_via:
        via, x, y = args.remove_via
        match, = [i for i in layout.top_cell().each_inst()
                  if i.cell.name == via and i.trans.disp == db.Vector(int(x), int(y))]
        match.delete()
    components, nets = read_def(args.routed_def)
    pins = None
    if args.pins:
        with (gzip.open if args.pins.suffix == ".gz" else open)(args.pins, "rt") as stream:
            pins = json.load(stream), components, nets
    result = audit(layout, set(nets), pins)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["passed"] else 1)
