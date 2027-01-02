"""Check the NWell strips, the restored macro records and the GDS they produced."""
import gzip
import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path

import batch
import m2c1
import macro_stream
import well_patch
import well_ties

try:
    from klayout import db
except ImportError:
    db = None

ROOT = Path(__file__).resolve().parents[1]
FINAL = batch.IMPLEMENTATION
SRAM_GDS = m2c1.PDK / "libs.ref/sg13g2_sram/gds/RM_IHPSG13_2P_1024x32_c2_bm_bist.gds"
SITES = [[x, y] for y in (438.09, 1670.37) for x in (64.08, 773.52, 1023.12, 1732.56)]


def digest(path, opener=open):
    with opener(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def record(kind, body=b""):
    body += b"\0" * (len(body) % 2)
    return struct.pack(">HBB", len(body) + 4, kind, 0) + body


def structure(name, *elements):
    return record(0x05, bytes(24)) + record(0x06, name.encode()) + b"".join(elements) + record(0x07)


def library(*structures, units=b"\x01" * 16):
    return record(0x00, b"\x02\x58") + record(0x01, bytes(24)) + record(0x02, b"LIB") + \
        record(0x03, units) + b"".join(structures) + record(0x04)


class MacroRecords(unittest.TestCase):
    first, second = record(0x0A) + record(0x12, b"leaf") + record(0x11), record(0x08) + record(0x11)

    def test_macro_structures_come_back_verbatim(self):
        macro = library(structure("leaf"), structure("sram", self.first, self.second))
        chip = library(structure("sram", self.second, self.first), structure("cell", self.second),
                       structure("leaf"), structure("top", self.first))
        data, count, replaced = macro_stream.splice(chip, macro)
        head, found, tail, _ = macro_stream.split(data)
        self.assertEqual((count, replaced), (2, 1))
        self.assertEqual(list(found), ["leaf", "sram", "cell", "top"])
        original = macro_stream.split(macro)[1]
        placed = macro_stream.split(chip)[1]
        self.assertEqual({name: found[name] for name in original}, original)
        self.assertEqual({name: found[name] for name in ("cell", "top")},
                         {name: placed[name] for name in ("cell", "top")})
        self.assertEqual((head, tail), (macro_stream.split(chip)[0], record(0x04)))
        # A second pass changes nothing.
        self.assertEqual(macro_stream.splice(data, macro), (data, 2, 0))

    def test_refusals(self):
        macro = library(structure("leaf"), structure("sram", self.first))
        with self.assertRaisesRegex(ValueError, "lacks macro structures"):
            macro_stream.splice(library(structure("sram", self.first), structure("top")), macro)
        with self.assertRaisesRegex(ValueError, "units differ"):
            macro_stream.splice(library(structure("leaf"), structure("sram"), units=b"\x02" * 16), macro)
        with self.assertRaisesRegex(ValueError, "appears twice"):
            macro_stream.split(library(structure("leaf"), structure("leaf")))
        with self.assertRaisesRegex(ValueError, "No ENDLIB"):
            macro_stream.split(library(structure("leaf"))[:-4])


class EnclosureFilter(unittest.TestCase):
    def test_one_side_or_two_opposite_sides(self):
        far = {"left": 200, "right": 200, "bottom": 200, "top": 200}
        for short, expected in (((), True), (("top",), True), (("top", "bottom"), True),
                                (("left", "right"), True), (("top", "left"), False),
                                (("top", "bottom", "left"), False)):
            self.assertEqual(m2c1.allowed(dict(far, **dict.fromkeys(short, 35))), expected, short)
        # Exactly at the limit is not short.
        self.assertTrue(m2c1.allowed(dict(far, top=35, left=50)))


@unittest.skipUnless(db, "needs the klayout module")
class Strips(unittest.TestCase):
    """Two rows share one NWell. The lower row is cut between x = 10 and 30 µm."""

    def layout(self, tie_gap=240, activ=None):
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("top")
        row = layout.create_cell("row")
        row.shapes(layout.layer(31, 0)).insert(db.Box(0, 0, 40000, 2000))
        row.shapes(layout.layer(1, 0)).insert(db.Box(0, tie_gap, 40000, tie_gap + 300))
        top.insert(db.CellInstArray(row.cell_index(), db.Trans(0, 5000)))
        cut = layout.create_cell("cut")
        cut.shapes(layout.layer(31, 0)).insert(db.Box(0, 0, 10000, 2000))
        for left in (0, 30000):
            top.insert(db.CellInstArray(cut.cell_index(), db.Trans(left, 3000)))
        if activ:
            top.shapes(layout.layer(1, 0)).insert(activ)
        return layout

    def markers(self, gap=0.24):
        tie = 5.0 + gap
        return [("top", [(10.0, 5.0), (10.0, 4.93)], [(10.196, tie), (10.0, tie)]),
                ("top", [(30.0, 4.93), (30.0, 5.0)], [(30.0, tie), (29.804, tie)])]

    def test_one_strip_per_cut_row(self):
        layout = self.layout()
        top = layout.top_cell()
        found, boxes, before, after = well_patch.patch(layout, self.markers())
        self.assertEqual(boxes, [db.Box(10000, 4930, 30000, 5000)])
        self.assertEqual((before, after), ([1, 1], [0, 0]))
        self.assertEqual([end[:4] for end in found], [(10000, 5000, 1, 1), (30000, 5000, 1, -1)])
        # The rows keep their own NWell. Only the strip is at top level.
        self.assertEqual(top.shapes(layout.layer(31, 0)).size(), 1)

    def test_strip_above_a_tie_below(self):
        flipped = [(cell, [(x, 10.0 - y) for x, y in well], [(x, 10.0 - y) for x, y in activ])
                   for cell, well, activ in self.markers()]
        found = well_patch.ends(flipped, 0.001)
        self.assertEqual(well_patch.strips(found, 310), [db.Box(10000, 5000, 30000, 5070)])

    def test_refusals(self):
        markers = self.markers()
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            well_patch.strips(well_patch.ends(markers[:1], 0.001), 310)
        with self.assertRaisesRegex(ValueError, "do not face"):
            well_patch.strips(well_patch.ends([markers[0], markers[0]], 0.001), 310)
        # N+Activ 0.5 µm below the strip is too close to leave unreviewed.
        with self.assertRaisesRegex(ValueError, "within 1000 nm"):
            well_patch.patch(self.layout(activ=db.Box(15000, 4000, 16000, 4430)), markers)
        # The continuing row must cover the whole seam.
        layout = self.layout()
        with self.assertRaisesRegex(ValueError, "straight NWell edge"):
            well_patch.attach(layout.top_cell(), db.Box(10000, 4930, 45000, 5000), 1)
        with self.assertRaisesRegex(ValueError, "Only top-level"):
            well_patch.patch(self.layout(), [("row",) + markers[0][1:], markers[1]])

    def test_readback_requires_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, written = Path(tmp) / "source.gds", Path(tmp) / "written.gds"
            self.layout().write(str(source))
            layout = self.layout()
            _, boxes, _, _ = well_patch.patch(layout, self.markers())
            layout.write(str(written))
            well_patch.readback(source, written, boxes)
            layout.top_cell().shapes(layout.layer(8, 0)).insert(db.Box(0, 0, 100, 100))
            layout.write(str(written))
            with self.assertRaisesRegex(ValueError, "differs outside"):
                well_patch.readback(source, written, boxes)
            with self.assertRaisesRegex(ValueError, "Top-level NWell"):
                well_patch.readback(source, written, boxes[:0])


class Implementation(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((FINAL / "record.json").read_text())
        self.patch = json.loads((FINAL / "patch.json").read_text())
        self.stream = json.loads((FINAL / "stream.json").read_text())

    def test_artifacts(self):
        stored, raw = self.record["artifact_sha256"], self.record["uncompressed_sha256"]
        self.assertEqual(stored.keys(), {p.relative_to(FINAL).as_posix() for p in FINAL.rglob("*")
                                         if p.is_file() and p != FINAL / "record.json"})
        for name, sha in stored.items():
            self.assertEqual(digest(FINAL / name), sha, name)
        self.assertEqual(raw, {"npu_top.gds.gz": self.record["exports"]["npu_top.gds"]})
        self.assertEqual(digest(FINAL / "npu_top.gds.gz", gzip.open), raw["npu_top.gds.gz"])
        for key in ("filled_record", "marker_record"):
            self.assertEqual(digest(ROOT / self.record[key]), self.record[key + "_sha256"])
        for name, sha in self.record["input_sha256"].items():
            self.assertEqual(digest(ROOT / name), sha, name)

    def test_chain_from_the_filled_layout(self):
        filled = json.loads((batch.FILLED / "record.json").read_text())["exports"]
        exports = self.record["exports"]
        self.assertEqual({name for name in filled if filled[name] != exports[name]}, {"npu_top.gds"})
        # Filled GDS -> NWell strips -> macro records, each step naming its input.
        self.assertEqual(self.patch["source_sha256"], filled["npu_top.gds"])
        self.assertEqual(self.stream["source_sha256"], self.patch["gds_sha256"])
        self.assertEqual(self.stream["gds_sha256"], exports["npu_top.gds"])
        self.assertEqual(self.patch["markers_sha256"], digest(well_patch.MARKERS))
        self.assertEqual(well_patch.FILLED, batch.FILLED)
        change = self.record["change"]
        self.assertEqual(change["nwell"]["strips_um"], self.patch["strips_um"])
        self.assertEqual(change["nwell"]["intermediate_gds_sha256"], self.patch["gds_sha256"])
        self.assertEqual(change["macro_records"]["macro_gds_sha256"], self.stream["macro_sha256"])

    def test_strips_cover_the_eight_marked_row_ends(self):
        self.assertEqual(self.patch["row_ends_um"], SITES)
        corners = {min(well, key=lambda point: abs(point[1] - activ[0][1]))
                   for _, well, activ in well_ties.markers(well_patch.MARKERS)}
        self.assertEqual(corners, {tuple(site) for site in SITES})
        self.assertEqual(self.patch["strips_um"],
                         [[left, round(y - 0.07, 2), right, y] for y in (438.09, 1670.37)
                          for left, right in ((64.08, 773.52), (1023.12, 1732.56))])
        self.assertEqual(self.patch["separations_below_limit"], {"before": [1] * 8, "after": [0] * 8})
        self.assertEqual((self.patch["rule"], self.patch["limit_um"]), ("NW.d", 0.31))
        self.assertEqual((self.stream["macro_structures"], self.stream["structures_with_reordered_records"]),
                         (175, 160))

    @unittest.skipUnless(db, "needs the klayout module")
    def test_committed_gds_is_the_filled_layout_plus_the_strips(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for name, folder in (("final", FINAL), ("filled", batch.FILLED)):
                paths[name] = Path(tmp) / f"{name}.gds"
                paths[name].write_bytes(gzip.decompress((folder / "npu_top.gds.gz").read_bytes()))
            boxes = [db.Box(*(round(v * 1000) for v in strip)) for strip in self.patch["strips_um"]]
            well_patch.readback(paths["filled"], paths["final"], boxes)
            if SRAM_GDS.exists():
                self.assertEqual(digest(SRAM_GDS), self.stream["macro_sha256"])
                original = macro_stream.split(SRAM_GDS.read_bytes())[1]
                written = macro_stream.split(paths["final"].read_bytes())[1]
                self.assertEqual(list(written)[:len(original)], list(original))
                self.assertTrue(all(written[name] == records for name, records in original.items()))


if __name__ == "__main__":
    unittest.main()
