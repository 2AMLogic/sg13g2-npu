"""Check how lvs.py turns labelled output nets into top-level pins."""
import unittest

import lvs

DEF = """VERSION 5.8 ;
UNITS DISTANCE MICRONS 1000 ;
PINS 3 ;
    - clk + NET clk + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -100 -360 ) ( 100 360 )
        + PLACED ( 360 1194060 ) N ;
    - out[0] + NET u.out\\[0\\] + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -100 -360 ) ( 100 360 )
        + PLACED ( 879840 360 ) N ;
    - out[1] + NET u.out\\[1\\] + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -100 -360 ) ( 100 360 )
        + PLACED ( 880800 360 ) N ;
END PINS
"""
NETLIST = """* extracted
.SUBCKT npu_top clk
+ other
X1 clk u_out[0] buf
X2 clk
+ u_out[1] buf
X3 u_out[10] clk buf
.ENDS npu_top
.SUBCKT buf A X
.ENDS buf
"""


def net(name, pin, *labels):
    return {"name": name, "pin": pin,
            "label_positions_um": [{"text": text, "x_um": x, "y_um": y} for text, x, y in labels]}


def extract():
    return {"nets": [net("clk", True, ("clk", 0.36, 1194.06)), net("other", True),
                     net("u_out[0]", False, ("out[0]", 879.84, 0.36)),
                     net("u_out[1]", False, ("out[1]", 880.8, 0.36)), net("u_out[10]", False)]}


class Promotion(unittest.TestCase):
    def setUp(self):
        self.pins = lvs.def_pins(DEF)

    def test_def_pins(self):
        self.assertEqual(self.pins, {"clk": ("clk", 0.36, 1194.06), "out[0]": ("u.out\\[0\\]", 879.84, 0.36),
                                     "out[1]": ("u.out\\[1\\]", 880.8, 0.36)})
        with self.assertRaisesRegex(ValueError, "Read 3 of 4"):
            lvs.def_pins(DEF.replace("PINS 3", "PINS 4"))

    def test_labelled_nets_become_pins(self):
        netlist, found = lvs.promote(NETLIST, extract(), self.pins)
        self.assertEqual(netlist, """* extracted
.SUBCKT npu_top clk
+ other
+ out[0]
+ out[1]
X1 clk out[0] buf
X2 clk
+ out[1] buf
X3 u_out[10] clk buf
.ENDS npu_top
.SUBCKT buf A X
.ENDS buf
""")
        self.assertEqual(found, [
            {"pin": "out[0]", "def_net": "u.out\\[0\\]", "layout_net": "u_out[0]",
             "label_um": [879.84, 0.36], "def_um": [879.84, 0.36]},
            {"pin": "out[1]", "def_net": "u.out\\[1\\]", "layout_net": "u_out[1]",
             "label_um": [880.8, 0.36], "def_um": [880.8, 0.36]}])

    def test_nothing_to_promote(self):
        data = extract()
        data["nets"][2:4] = [net("out[0]", True, ("out[0]", 879.84, 0.36)),
                             net("out[1]", True, ("out[1]", 880.8, 0.36))]
        self.assertEqual(lvs.promote(NETLIST, data, self.pins), (NETLIST, []))

    def test_label_must_agree_with_the_def(self):
        def refused(change, message):
            data = extract()
            change(data["nets"])
            with self.assertRaisesRegex(ValueError, message):
                lvs.promote(NETLIST, data, self.pins)

        # Two output labels swapped between their nets.
        def swap(nets):
            first, second = nets[2]["label_positions_um"], nets[3]["label_positions_um"]
            nets[2]["label_positions_um"], nets[3]["label_positions_um"] = second, first
        refused(swap, r"out\[0\]: label on u_out\[1\]")
        refused(lambda nets: nets[2]["label_positions_um"].clear(), r"out\[0\]: 0 labels")
        refused(lambda nets: nets[4]["label_positions_um"].append({"text": "out[1]", "x_um": 1, "y_um": 1}),
                r"out\[1\]: 2 labels")
        refused(lambda nets: nets[2]["label_positions_um"][0].update(x_um=879.85), r"out\[0\]: label on")
        refused(lambda nets: nets.append(net("out[1]", False)), r"out\[1\]: name already in use")
        with self.assertRaisesRegex(ValueError, "absent from the npu_top body"):
            lvs.promote(NETLIST.replace("u_out[1] buf", "u_out[2] buf"), extract(), self.pins)


class Acceptance(unittest.TestCase):
    def test_every_reference_port_needs_a_layout_pin(self):
        report = {"status": "match",
                  "power_connectivity": {"status": "match", "unchecked_expected_pins": [], "excluded_pins": []},
                  "pin_set_difference": {"layout_only_pins": ["VDD", "VSS"], "reference_only_pins_count": 0}}
        self.assertTrue(lvs.accepted(report))
        power = report["power_connectivity"]
        for change in ({"status": "mismatch"}, {"power_connectivity": dict(power, status="unmeasured")},
                       {"power_connectivity": dict(power, unchecked_expected_pins=["VDD!"])},
                       {"power_connectivity": dict(power, excluded_pins=["VSS!"])},
                       {"power_connectivity": {"status": "match"}}, {"power_connectivity": None},
                       # 32 outputs compared as internal nets, as before the label promotion.
                       {"pin_set_difference": {"reference_only_pins_count": 32}},
                       {"pin_set_difference": {}}):
            self.assertFalse(lvs.accepted(dict(report, **change)), change)


if __name__ == "__main__":
    unittest.main()
