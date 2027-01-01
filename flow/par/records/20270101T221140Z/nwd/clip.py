"""Clip one NW.d site and write it with and without an NWell extension.

python clip.py npu_top.gds clip.gds patched.gds

The window cuts shapes at its edges. Compare rule counts between the two
outputs only. Neither file is a layout under signoff.
"""
import sys
import klayout.db as db
src, out, patched = sys.argv[1:4]
ly = db.Layout(); ly.read(src)
dbu = ly.dbu
box = db.Box(*(round(v / dbu) for v in (44.0, 418.0, 84.0, 458.0)))
idx = ly.clip(ly.top_cell().cell_index(), box)
cell = ly.cell(idx)
cell.name = "clip"
opts = db.SaveLayoutOptions(); opts.gds2_write_timestamps = False
opts.clear_cells(); opts.add_cell(idx)
ly.write(out, opts)
# Candidate: extend NWell 0.07 um below the continuing row, along the cut row's side.
cell.shapes(ly.layer(31, 0)).insert(db.Box(*(round(v / dbu) for v in (64.08, 438.02, 84.0, 438.09))))
ly.write(patched, opts)
print("clip cells", len(list(cell.called_cells())) + 1)
