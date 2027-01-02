"""Store the SRAM structures of a merged GDS exactly as the PDK stream has them.

KLayout orders the elements of a cell its own way when it writes a layout.
The geometry and hierarchy are unchanged, but deep-mode results can depend
on that order. This copies each SRAM structure verbatim from the PDK GDS.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

BGNSTR, STRNAME, ENDSTR, ENDLIB, UNITS = 0x05, 0x06, 0x07, 0x04, 0x03


def split(data):
    """Return the library header, {structure name: its records} in stream order and the trailer."""
    offset, start, name, units = 0, None, None, None
    head, structures = None, {}
    while offset < len(data):
        length, kind = struct.unpack_from(">HB", data, offset)
        if length < 4:
            raise ValueError(f"Bad record length at byte {offset}")
        if kind == UNITS:
            units = data[offset:offset + length]
        elif kind == BGNSTR:
            if head is None:
                head = data[:offset]
            start = offset
        elif kind == STRNAME:
            name = data[offset + 4:offset + length].rstrip(b"\0").decode()
        elif kind == ENDSTR:
            if name in structures:
                raise ValueError(f"Structure {name} appears twice")
            structures[name] = data[start:offset + length]
            start = name = None
        elif kind == ENDLIB:
            if start is not None or head is None:
                raise ValueError("Unterminated or empty library")
            return head, structures, data[offset:], units
        offset += length
    raise ValueError("No ENDLIB record")


def splice(chip, macro):
    """Put the macro's structures first, verbatim, then the chip's other structures."""
    head, placed, tail, units = split(chip)
    _, original, _, macro_units = split(macro)
    if units != macro_units:
        raise ValueError("Database units differ")
    missing = sorted(set(original) - set(placed))
    if missing:
        raise ValueError(f"Chip lacks macro structures: {missing[:5]}")
    rest = [records for name, records in placed.items() if name not in original]
    replaced = sum(placed[name] != records for name, records in original.items())
    return head + b"".join(original.values()) + b"".join(rest) + tail, len(original), replaced


def identical(first, second):
    """Compare two streams cell by cell at zero tolerance with KLayout."""
    from klayout import db
    layouts = []
    for path in (first, second):
        layout = db.Layout()
        layout.read(str(path))
        layouts.append(layout)
    return db.LayoutDiff().compare(layouts[0].top_cell(), layouts[1].top_cell(), 0, 0)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chip", type=Path, help="merged GDS")
    parser.add_argument("macro", type=Path, help="SRAM GDS from the pinned PDK")
    parser.add_argument("out", type=Path, help="new directory for npu_top.gds and stream.json")
    args = parser.parse_args()
    chip, macro = args.chip.read_bytes(), args.macro.read_bytes()
    data, count, replaced = splice(chip, macro)
    args.out.mkdir()
    gds = args.out / "npu_top.gds"
    gds.write_bytes(data)
    if not identical(args.chip, gds):
        raise SystemExit("Layout differs after restoring the macro structures")
    _, written, _, _ = split(data)
    _, original, _, _ = split(macro)
    if any(written[name] != records for name, records in original.items()):
        raise SystemExit("A macro structure differs from the PDK stream")
    report = {"source_sha256": sha256(chip), "macro_sha256": sha256(macro), "gds_sha256": sha256(data),
              "macro_structures": count, "structures_with_reordered_records": replaced,
              "structures": len(written),
              "readback": "identical to the source at zero tolerance, macro structures byte-identical to the PDK"}
    (args.out / "stream.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
