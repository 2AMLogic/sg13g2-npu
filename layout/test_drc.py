"""Exercise native coverage checks without running a full-chip deck."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import drc
import fill_odb

try:
    from klayout import db
except ImportError:
    db = None
else:
    import fill


class Coverage(unittest.TestCase):
    def test_missing_or_unknown_is_not_clean(self):
        assertion = {"satisfied": True, "kind": "expected_rule_category_names",
                     "expected_names": ["a", "b"]}
        coverage = {"known": True, "checked": ["a", "b"], "unknown": [], "skipped": []}
        data = {"coverage": coverage, "coverage_assertion": assertion}
        self.assertTrue(drc.covered(data))
        self.assertFalse(drc.covered({"coverage": coverage}))
        for change in ({"known": False}, {"checked": ["a"]}, {"checked": ["a", "c"]},
                       {"skipped": ["c"]}, {"unknown": ["x"]}):
            self.assertFalse(drc.covered(dict(data, coverage=dict(coverage, **change))))

    def test_both_density_runs_required(self):
        for outcomes in ([False], [True, False], [True, True]):
            with tempfile.TemporaryDirectory() as tmp, patch.object(drc, "run") as run:
                run.side_effect = outcomes
                self.assertEqual(drc.verify("chip.gds", Path(tmp), "density", timeout_s=7200),
                                 all(outcomes))
                self.assertEqual([c.args[-1] for c in run.call_args_list],
                                 ["low", "high"][:len(outcomes)])
                for call in run.call_args_list:
                    self.assertEqual(call.kwargs["timeout_s"], 7200)

    @unittest.skipUnless(db, "requires KLayout")
    def test_complementary_fixtures(self):
        # Both local bounds, both global bounds and the seven slit checks.
        expected = {"AFil.g", "AFil.g1", "AFil.g2", "AFil.g3", "GFil.g", "LBE.i"}
        for n in range(1, 6):
            expected.update(f"M{n}{rule}" for rule in (".j", ".k", "Fil.h", "Fil.k"))
        expected.update(f"TM{n}.{rule}" for n in (1, 2) for rule in ("c", "d"))
        slits = {"Slt.i_" + layer for layer in ["M1", "M2", "M3", "M4", "M5", "TM1", "TM2"]}
        controls = set()
        with tempfile.TemporaryDirectory() as tmp:
            for level in ("low", "high"):
                args = drc.density_control(Path(tmp), level)
                flags = dict(zip(args[::2], args[1::2]))
                fired = set(flags["--negative-control-categories"].split(","))
                names = flags["--expect-rule-categories-file"].read_text().splitlines()
                self.assertEqual(set(names), fired | slits)
                controls.update(fired)
                layout = db.Layout()
                layout.read(str(flags["--negative-control"]))
                for layer in (1, 8, 10, 30, 50, 67, 126, 134):
                    box = layout.top_cell().bbox(layout.layer(layer, 0))
                    self.assertEqual(box.width(), 820000 if level == "low" else 2000000)
        self.assertEqual(controls, expected)


class DefReadback(unittest.TestCase):
    def test_no_moved_fill_or_other_def_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "metal.txt").write_text("Metal1 0 0 2000 2000\n")
            path = out / "npu_top.def"
            digest = hashlib.sha256(b"START\nEND\n").hexdigest()
            data = ("START\nFILLS 1 ;\n    - LAYER Metal1 RECT ( 0 0 ) ( 2000 2000 ) ;\n"
                    "END FILLS\nEND\n")
            path.write_text(data)
            fill_odb.verify_def(out, digest)
            for old, new in [("Metal1", "Metal2"), ("2000", "2005"), ("1 ;", "2 ;"),
                             ("START", "CHANGED"), ("END\n", "MISSING\n")]:
                path.write_text(data.replace(old, new))
                with self.assertRaises(ValueError):
                    fill_odb.verify_def(out, digest)


@unittest.skipUnless(db, "requires KLayout")
class Fill(unittest.TestCase):
    def test_clipping(self):
        die = db.Box(0, 0, 18000, 18000)
        keepout = db.Region(db.Box(2200, 0, 4400, 17000))
        allowed = db.Region(die) - keepout
        boxes = fill.clipped_boxes(die, allowed)
        self.assertGreater(boxes.area(), 0)
        self.assertTrue((boxes - allowed).is_empty())
        self.assertTrue(boxes.width_check(1000).is_empty())
        self.assertTrue(boxes.space_check(610).is_empty())
        self.assertTrue(boxes.non_rectangles().is_empty())
        for box in (shape.bbox() for shape in boxes.each()):
            self.assertLessEqual(max(box.width(), box.height()), 5000)

    def test_readback_rejects_changed_wiring(self):
        layout = db.Layout()
        top = layout.create_cell("test")
        wire = layout.layer(8, 0)
        top.shapes(wire).insert(db.Box(0, 0, 100, 100))
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "source.gds")
            result = Path(tmp, "result.gds")
            layout.write(str(source))
            area = db.Region(db.Box(0, 0, 25000, 25000))
            for layer in (1, *fill.METALS):
                fill.place(layout, layer, area)
            layout.write(str(result))
            with tempfile.TemporaryFile("w+") as out:
                fill.export(source, result, out)
                out.seek(0)
                self.assertEqual({line.split()[0] for line in out}, set(fill.METALS.values()))
                top.shapes(wire).clear()
                layout.write(str(result))
                with self.assertRaisesRegex(ValueError, "outside fill"):
                    fill.export(source, result, out)
