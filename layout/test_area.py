"""Check the block area measurement on small layouts and the committed report."""
import contextlib
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def write(self, folder, name, layout):
        path = Path(folder, name)
        layout.write(str(path))
        return path

    def test_arrays_count_every_placement(self):
        for columns, rows, banks in ((2, 2, 4), (2, 4, 8)):
            layout = self.layout(banks=0)
            sram = layout.cell(area.SRAM).cell_index()
            for row in range(rows):
                layout.cell("top").insert(db.CellInstArray(
                    sram, db.Trans(0, 2000 * row), db.Vector(3000, 0), db.Vector(0, 1000), columns, 1))
            with self.subTest(banks=banks), tempfile.TemporaryDirectory() as folder:
                gds, def_file = self.write(folder, "top.gds", layout), Path(folder, "top.def")
                def_file.write_text(DEF)
                stored = db.Layout()
                stored.read(str(gds))
                self.assertEqual(sum(1 for _ in stored.top_cell().each_inst()), rows)
                if banks == 4:
                    self.assertEqual(area.report(gds, def_file)["sram_placements"], 4)
                else:
                    with self.assertRaisesRegex(ValueError, "8 SRAM placements"):
                        area.report(gds, def_file)

    def test_hashes_identify_the_measured_bytes(self):
        """Replace each input right after its first access, whichever call makes it."""
        with tempfile.TemporaryDirectory() as folder:
            gds, def_file = self.write(folder, "top.gds", self.layout()), Path(folder, "top.def")
            other_gds, other_def = self.write(folder, "other.gds", self.layout(banks=3)), Path(folder, "other.def")
            def_file.write_text(DEF)
            other_def.write_text(DEF.replace("20000", "30000"))
            measured = [hashlib.sha256(path.read_bytes()).hexdigest() for path in (gds, def_file)]
            swaps = {gds: other_gds, def_file: other_def}

            def swapping(call, target):
                def wrapper(*args, **kwargs):
                    result = call(*args, **kwargs)
                    other = swaps.pop(Path(args[target]), None)
                    if other:
                        other.replace(args[target])
                    return result
                return wrapper

            with contextlib.ExitStack() as stack:
                for owner, name, target in ((Path, "open", 0), (Path, "read_bytes", 0),
                                            (Path, "read_text", 0), (db.Layout, "read", 1)):
                    stack.enter_context(mock.patch.object(owner, name, swapping(getattr(owner, name), target)))
                result = area.report(gds, def_file)
            self.assertEqual(swaps, {})
            self.assertEqual([result["gds_sha256"], result["def_sha256"]], measured)
            self.assertEqual((result["width_um"], result["sram_placements"]), (20, 4))
            # The replacements are in place and would not pass.
            with self.assertRaisesRegex(ValueError, "not the DEF die area"):
                area.report(gds, def_file)


if __name__ == "__main__":
    unittest.main()
