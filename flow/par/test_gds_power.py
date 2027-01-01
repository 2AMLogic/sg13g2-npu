"""Geometry controls for the merged-GDS supply check (needs KLayout)."""
import importlib.util
import unittest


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

    def probe_sram(self, y):
        import klayout.db as db

        top = self.layout.top_cell()
        master = self.layout.create_cell("RM_IHPSG13_2P_1024x32_c2_bm_bist")
        master.shapes(self.layout.layer(10, 0)).insert(db.Box(-2, -2, 2, 2))
        master.shapes(self.layout.layer(10, 25)).insert(db.Text("A<0>", 0, 0))
        top.insert(db.CellInstArray(master.cell_index(), db.Trans(50, y)))
        request = {"macros": [{"instance": "bank", "orientation": "R0",
                               "x_um": 50 * self.layout.dbu}]}
        net = {"net": "signal", "pins": [{"instance": "bank", "pin": "A[0]"}]}
        check = {"unresolved_nets": [net], "open_nets": []}
        response = {"congestion": {"completeness": {"pin_connectivity": check}}}
        return self.audit(self.layout, {"signal"}, pins=(request, response))

    def test_label_on_transformed_sram(self):
        self.assertEqual(self.probe_sram(2)["sram_access"],
                         {"nets": 1, "pins_per_instance": {"bank": 1}})

    def test_disconnected_sram_signal(self):
        with self.assertRaisesRegex(ValueError, "Disconnected signal"):
            self.probe_sram(30)
