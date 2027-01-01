"""Transfer the metal fill read back by fill.py to an OpenDB copy.

openroad -python layout/fill_odb.py flow/build/filled
"""
import hashlib
import json
import sys
from pathlib import Path


def verify_def(out, expected):
    """Match every GDS rectangle in order and the original DEF outside FILLS."""
    digest = hashlib.sha256()
    with (out / "npu_top.def").open("rb") as stream, (out / "metal.txt").open() as metal:
        for line in stream:
            if line.startswith(b"FILLS "):
                break
            digest.update(line)
        else:
            raise ValueError("Missing DEF FILLS")
        count = 0
        for count, shape in enumerate(metal, 1):
            layer, x1, y1, x2, y2 = shape.split()
            rect = f"- LAYER {layer} RECT ( {x1} {y1} ) ( {x2} {y2} ) ;"
            if stream.readline().strip() != rect.encode():
                raise ValueError(f"DEF fill {count} differs from GDS")
        if line.strip() != f"FILLS {count} ;".encode() or stream.readline().strip() != b"END FILLS":
            raise ValueError("DEF fill count differs from GDS")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError("DEF differs outside FILLS")
    print(f"Matched {count} DEF rectangles and original DEF {expected}")


def main(out):
    import odb
    from openroad import Design, Tech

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
    verify_def(out, hashes["npu_top.def.gz"])
    design.writeDb(str(target))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
