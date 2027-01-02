"""Four placed SRAMs alone: P_A keeps the chip's macro records, P_B the PDK's."""
import struct, sys
sys.path.insert(0, "layout")
import macro_stream as ms
chip, pdk, out = sys.argv[1:4]
MASTER = b"RM_IHPSG13_2P_1024x32_c2_bm_bist"
data = open(chip, "rb").read(); macro = open(pdk, "rb").read()
head, placed, tail, _ = ms.split(data)
_, original, _, _ = ms.split(macro)
top = placed["npu_top"]
# Keep BGNSTR and STRNAME, then only the SREF elements that place the master.
offset, kept, element, lead = 0, [], [], True
while offset < len(top):
    length, kind = struct.unpack_from(">HB", top, offset)
    rec = top[offset:offset + length]
    if lead and kind in (0x05, 0x06):
        kept.append(rec)
    elif kind == 0x07:
        kept.append(rec)
    else:
        lead = False
        element.append((kind, rec))
        if kind == 0x11:
            if element[0][0] == 0x0A and any(k == 0x12 and r[4:].rstrip(b"\0") == MASTER for k, r in element):
                kept.extend(r for _, r in element)
            element = []
    offset += length
small = b"".join(kept)
a = head + b"".join(placed[n] for n in placed if n in original) + small + tail
b = head + b"".join(original.values()) + small + tail
open(out + "/P_A.gds", "wb").write(a); open(out + "/P_B.gds", "wb").write(b)
print("identical", ms.identical(out + "/P_A.gds", out + "/P_B.gds"))
from klayout import db
ly = db.Layout(); ly.read(out + "/P_B.gds")
print("top", ly.top_cell().name, "cells", ly.cells(), [str(i.trans) for i in ly.top_cell().each_inst()])
