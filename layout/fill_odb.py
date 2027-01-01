"""Transfer the metal fill read back by fill.py to an OpenDB copy.

openroad -python layout/fill_odb.py flow/build/filled
"""
import hashlib
import json
import sys
from pathlib import Path

import odb
from openroad import Design, Tech


def main(out):
    source = Path("flow/build/par/npu_top_route.odb")
    record = Path("flow/par/records/20270101T143424Z/record.json")
    hashes = json.loads(record.read_text())["uncompressed_sha256"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != hashes[source.name + ".gz"]:
        raise ValueError("Expected the unmodified #15 OpenDB database")
    target = out / source.name
    if target.exists():
        raise FileExistsError(target)
    tech = Tech()
    design = Design(tech)
    design.readDb(str(source))
    block = design.getBlock()
    if block.getDbUnitsPerMicron() != 1000 or len(block.getFills()):
        raise ValueError("Expected an unfilled database in nm")
    # Activ is a GDS-only layer in this technology. Retain all seven
    # routing layers' fill as FILLS, separate from signal and power wires.
    layers = {layer.getName(): layer for layer in block.getDb().getTech().getLayers()}
    metals = set()
    with (out / "metal.txt").open() as stream:
        for line in stream:
            name, *coords = line.split()
            metals.add(name)
            odb.dbFill_create(block, False, 0, layers[name], *map(int, coords))
    if metals != {"Metal1", "Metal2", "Metal3", "Metal4", "Metal5", "TopMetal1", "TopMetal2"}:
        raise ValueError("Unexpected fill layer inventory")
    print("Metal fill rectangles", len(block.getFills()))
    design.writeDef(str(out / "npu_top.def"))
    design.writeDb(str(target))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
