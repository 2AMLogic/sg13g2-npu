"""Geometry controls for the merged-GDS supply check (needs KLayout)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(importlib.util.find_spec("klayout"), "install klayout to exercise GDS extraction")
class SupplyContacts(unittest.TestCase):
    def setUp(self):
        import klayout.db as db
        from gds_power import STACK, audit

        self.layout = db.Layout()
        self.audit = audit
        top = self.layout.create_cell("npu_top")
        stack = self.layout.create_cell("via_stack")
        for layer in STACK:
            stack.shapes(self.layout.layer(layer, 0)).insert(db.Box(-10, -10, 10, 10))
        for name, x in (("VDD", 0), ("VSS", 100)):
            top.insert(db.CellInstArray(stack.cell_index(), db.Trans(x, 0)))
            top.shapes(self.layout.layer(134, 25)).insert(db.Text(name, x, 0))
            wire = top.shapes(self.layout.layer(134, 0)).insert(db.Box(x, 0, x+5, 20))
            wire.set_property(1, name)
        self.metal = top.shapes(self.layout.layer(10, 0))
        self.wire = self.metal.insert(db.Box(20, 0, 80, 5))
        self.wire.set_property(1, "signal")

    def test_clear(self):
        self.assertTrue(self.audit(self.layout, {"signal"})["passed"])

    def test_edge_contact_on_nested_pad(self):
        import klayout.db as db
        self.wire.box = db.Box(10, 0, 80, 5)
        report = self.audit(self.layout, {"signal"})
        self.assertFalse(report["passed"])
        self.assertEqual(report["signal_shorts"], {"VDD": ["signal"], "VSS": []})

    def test_missing_net(self):
        with self.assertRaisesRegex(ValueError, "inventory mismatch"):
            self.audit(self.layout, {"signal", "lost"})

    def test_bridged_supplies(self):
        import klayout.db as db
        self.wire.box = db.Box(0, 0, 100, 5)
        with self.assertRaisesRegex(ValueError, "shorted"):
            self.audit(self.layout, {"signal"})

    def probe_skipped(self, y=2, via=True):
        """Route SRAM pin A<0> to input A of a mirrored cell. klt misses the SRAM pin."""
        import klayout.db as db

        top = self.layout.top_cell()
        sram = self.layout.create_cell("sram")
        sram.shapes(self.layout.layer(189, 4)).insert(db.Box(0, 0, 10, 10))
        sram.shapes(self.layout.layer(10, 0)).insert(db.Box(0, 0, 4, 4))
        sram.shapes(self.layout.layer(10, 25)).insert(db.Text("A<0>", 2, 2))
        top.insert(db.CellInstArray(sram.cell_index(), db.Trans(40, y)))
        # The pin is 2 below the top edge, so 2 above the bottom once mirrored.
        cell = self.layout.create_cell("cell")
        cell.shapes(self.layout.layer(189, 4)).insert(db.Box(0, 0, 10, 20))
        cell.shapes(self.layout.layer(8, 0)).insert(db.Box(3, 16, 7, 20))
        cell.shapes(self.layout.layer(8, 25)).insert(db.Text("A", 5, 18))
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans(db.Trans.M0, 60, 20)))
        if via:
            cut = self.layout.create_cell("via")
            for layer in (8, 19, 10):
                cut.shapes(self.layout.layer(layer, 0)).insert(db.Box(-1, -1, 1, 1))
            top.insert(db.CellInstArray(cut.cell_index(), db.Trans(65, 2)))
        components = {"bank": ("sram", 40, y, "N"), "sink": ("cell", 60, 0, "FS")}
        nets = {"signal": [("bank", "A[0]"), ("sink", "A")]}
        net = {"net": "signal", "pins": [{"instance": "bank", "pin": "A[0]"}]}
        check = {"unresolved_nets": [net], "open_nets": []}
        response = {"congestion": {"completeness": {"pin_connectivity": check}}}
        return self.audit(self.layout, {"signal"}, pins=(response, components, nets))

    def test_all_terminals_of_skipped_net(self):
        report = self.probe_skipped()
        self.assertTrue(report["passed"])
        self.assertEqual(report["skipped_signals"],
                         {"nets": 1, "terminals": 2, "unresolved_per_instance": {"bank": 1},
                          "disconnected": {}})

    def test_open_at_unresolved_terminal(self):
        report = self.probe_skipped(y=30)
        self.assertFalse(report["passed"])
        self.assertEqual(report["skipped_signals"]["disconnected"], {"signal": ["bank/A[0]"]})

    def test_open_at_opposite_terminal(self):
        # klt located this terminal but skipped its net, so never checked it.
        report = self.probe_skipped(via=False)
        self.assertFalse(report["passed"])
        self.assertEqual(report["skipped_signals"]["disconnected"], {"signal": ["sink/A"]})

    def test_def_terminals_and_placement(self):
        from gds_power import read_def

        text = """COMPONENTS 2 ;
    - bank\\[0\\].u sram + FIXED ( 40 2 ) N ;
    - sink cell + SOURCE TIMING + PLACED ( 60 0 ) FS ;
END COMPONENTS
NETS 2 ;
    - a\\[0\\] ( PIN a\\[0\\] ) ( bank\\[0\\].u A[0] )
      ( sink A ) + USE SIGNAL
      + ROUTED Metal2 ( 0 0 ) ( 5 * ) ;
    - stub ( PIN stub ) + USE SIGNAL ;
END NETS
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "top.def")
            path.write_text(text)
            components, nets = read_def(path)
            self.assertEqual(components, {"bank[0].u": ("sram", 40, 2, "N"),
                                          "sink": ("cell", 60, 0, "FS")})
            self.assertEqual(nets, {"a[0]": [("PIN", "a[0]"), ("bank[0].u", "A[0]"), ("sink", "A")],
                                    "stub": [("PIN", "stub")]})
            path.write_text(text.replace("NETS 2", "NETS 3"))
            with self.assertRaisesRegex(ValueError, "NETS inventory"):
                read_def(path)
