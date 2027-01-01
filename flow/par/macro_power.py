"""Audit Metal4 SRAM pin figures in a routed OpenDB database.

openroad -python macro_power.py ROUTE.odb REPORT.json [--break-copy FAULT.odb]
The optional control removes only the Via4 drops onto bank 0's VDDARRAY!.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import odb
from openroad import Design, Tech

MASTER = 'RM_IHPSG13_2P_1024x32_c2_bm_bist'
RAILS = {'VDD!': 'VDD', 'VDDARRAY!': 'VDD', 'VSS!': 'VSS'}


def rect(box, x=0, y=0):
    return box.xMin() + x, box.yMin() + y, box.xMax() + x, box.yMax() + y


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def metal4_shapes(net):
    # The placed pad on Metal4, not the bounding box of the entire via stack.
    pads = {}
    for swire in net.getSWires():
        for box in swire.getWires():
            if not box.isVia():
                if box.getTechLayer().getName() == 'Metal4':
                    yield rect(box), box
                continue
            via = box.getBlockVia() or box.getTechVia()
            name = via.getName()
            if name not in pads:
                pads[name] = [rect(p) for p in via.getBoxes() if p.getTechLayer().getName() == 'Metal4']
            x, y = box.getViaXY()
            for a, b, c, d in pads[name]:
                yield (a + x, b + y, c + x, d + y), box


def supply_stack(net):
    """Count the terminal, rails and via stacks checked by check_power_grid."""
    layers = ["Metal1", "Metal2", "Metal3", "Metal4", "Metal5", "TopMetal1", "TopMetal2"]
    terminals = Counter(box.getTechLayer().getName() for term in net.getBTerms()
                        if term.getName() == net.getName() for pin in term.getBPins()
                        for box in pin.getBoxes())
    metal, vias = Counter(), Counter()
    for wire in net.getSWires():
        for box in wire.getWires():
            if box.isVia():
                via = box.getBlockVia() or box.getTechVia()
                vias[via.getBottomLayer().getName() + "-" + via.getTopLayer().getName()] += 1
            else:
                metal[box.getTechLayer().getName()] += 1
    # Metal2 and Metal3 carry landing pads in the M1-M4 via stacks.
    # Only the five requested strap layers have standalone wire segments.
    straps = ["Metal1", "Metal4", "Metal5", "TopMetal1", "TopMetal2"]
    complete = (terminals["TopMetal2"] > 0 and all(metal[layer] for layer in straps)
                and all(vias[a + "-" + b] for a, b in zip(layers, layers[1:])))
    return dict(terminal=terminals, metal=metal, vias=vias, complete=complete)


def audit(block):
    macros = sorted((i for i in block.getInsts() if i.getMaster().getName() == MASTER),
                    key=lambda i: i.getName())
    if len(macros) != 4:
        raise ValueError(f'expected four {MASTER} instances, found {len(macros)}')
    grid = {rail: list(metal4_shapes(block.findNet(rail))) for rail in ('VDD', 'VSS')}
    row_rails = {
        rail: [rect(box) for wire in block.findNet(rail).getSWires() for box in wire.getWires()
               if not box.isVia() and box.getTechLayer().getName() == 'Metal1']
        for rail in ('VDD', 'VSS')
    }
    row_crossings = []
    endpoints = []
    control_drops = {}
    for inst in macros:
        outline = rect(inst.getBBox())
        row_crossings.append(dict(instance=inst.getName(), **{
            rail: sum(overlaps(outline, shape) for shape in shapes)
            for rail, shapes in row_rails.items()
        }))
        near = {rail: [(pad, box) for pad, box in shapes if overlaps(rect(inst.getBBox()), pad)]
                for rail, shapes in grid.items()}
        for pin, expected in RAILS.items():
            term = inst.findITerm(pin)
            pins = [rect(p) for layer, p in term.getGeometries() if layer.getName() == 'Metal4']
            bound = term.getNet().getName() if term.getNet() else None
            touches = defaultdict(set)
            for rail, shapes in near.items():
                for pad, box in shapes:
                    for index, figure in enumerate(pins):
                        if overlaps(figure, pad):
                            touches[rail].add(index)
                            if inst.getName() == macros[0].getName() and pin == 'VDDARRAY!' and rail == expected:
                                if not box.isVia():
                                    raise ValueError('control pin also touches a Metal4 strap')
                                control_drops[box.getId()] = box
            crossed = sum(len(v) for k, v in touches.items() if k != expected)
            reached = len(touches[expected])
            endpoints.append(dict(instance=inst.getName(), pin=pin, net=bound, metal4_figures=len(pins),
                                  reached=reached, crossed=crossed, connected=bool(pins) and
                                  reached == len(pins) and not crossed and bound == expected))
    return endpoints, row_crossings, control_drops


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('database')
    p.add_argument('report', type=Path)
    p.add_argument('--break-copy', type=Path)
    args = p.parse_args()
    tech = Tech()
    design = Design(tech)
    design.readDb(args.database)
    block = design.getBlock()
    endpoints, row_crossings, drops = audit(block)
    stack = {rail: supply_stack(block.findNet(rail)) for rail in ("VDD", "VSS")}
    passed = (all(s['complete'] for s in stack.values()) and
              all(e['connected'] for e in endpoints) and
              all(row['VDD'] == row['VSS'] == 0 for row in row_crossings))
    report = dict(passed=passed, stack=stack, endpoints=endpoints, metal1_rail_crossings=row_crossings)
    if args.break_copy:
        report['control_vias_removed'] = len(drops)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    if not passed:
        raise SystemExit(1)
    if args.break_copy:
        if args.break_copy.exists() or not drops:
            raise ValueError('control requires a fresh output path and at least one drop')
        for box in drops.values():
            odb.dbSBox.destroy(box)
        design.writeDb(str(args.break_copy))


if __name__ == '__main__':
    main()
