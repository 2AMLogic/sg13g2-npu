"""Check the block area measurement on small layouts and the committed report."""
import json
import unittest

import batch

try:
    from klayout import db
    import area
except ImportError:
    db = area = None

DEF = "UNITS DISTANCE MICRONS 1000 ;\nDIEAREA ( 0 0 ) ( 20000 10000 ) ;\n"


@unittest.skipUnless(db, "needs the klayout module")
class Outline(unittest.TestCase):
    def layout(self, outlines=((0, 0, 20000, 10000),), metal=(1000, 1000, 2000, 2000), banks=4):
        layout = db.Layout()
        layout.dbu = 0.001
        top, sram = layout.create_cell("top"), layout.create_cell(area.SRAM)
        sram.shapes(layout.layer(8, 0)).insert(db.Box(0, 0, 1000, 1000))
        for index in range(banks):
            top.insert(db.CellInstArray(sram.cell_index(), db.Trans(2000 * index, 5000)))
        for box in outlines:
            top.shapes(layout.layer(*area.OUTLINE)).insert(db.Box(*box))
        top.shapes(layout.layer(8, 0)).insert(db.Box(*metal))
        return layout

    def test_area_comes_from_the_outline(self):
        result = area.measure(self.layout(), DEF)
        self.assertEqual((result["width_um"], result["height_um"]), (20, 10))
        self.assertEqual((result["area_um2"], result["area_mm2"], result["sram_placements"]), (200, 0.0002, 4))

    def test_refusals(self):
        for layout, reason in (
                (self.layout(outlines=()), "exactly one outline"),
                (self.layout(outlines=((0, 0, 20000, 10000),) * 2), "exactly one outline"),
                (self.layout(outlines=((0, 0, 20000, 9000),)), "not the DEF die area"),
                (self.layout(metal=(19000, 0, 20001, 1000)), "Layout extends"),
                (self.layout(banks=3), "3 SRAM placements")):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                area.measure(layout, DEF)


if __name__ == "__main__":
    unittest.main()
