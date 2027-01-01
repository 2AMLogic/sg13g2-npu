"""Verify the new route and both clock sweeps offline, including failed checks."""
import gzip
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import simulate
import timing
from test_baseline import HERE, ROOT, ROUTE, read, sha256, suite_names

RUN = HERE / "records/20270101T143424Z"
CHECK = HERE / "records/20270101T154353Z"
RTL = "verification/records/20270101T130043Z-6dc539de/record.json"


def report(name):
    with gzip.open(RUN / (name + ".gz"), "rt") as stream:
        return stream.read()


class Closure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = read(RUN / "record.json")
        cls.request = read(ROOT / cls.record["implementation"])
        cls.raw = cls.record["uncompressed_sha256"]

    def test_integrity(self):
        stored = self.record["artifact_sha256"]
        self.assertEqual(self.raw.keys(), {k for k in stored if k.endswith(".gz")})
        for name, digest in stored.items():
            with self.subTest(file=name):
                self.assertEqual(sha256(RUN / name), digest)
                if name in self.raw:
                    self.assertEqual(sha256(RUN / name, gzip.open), self.raw[name])
        inputs = self.record["input_sha256"]
        self.assertEqual(inputs["flow/build/pass0/route.odb"],
                         self.raw["pass0/npu_top_route_pass_0.odb.gz"])
        first = json.loads(report("pass0/npu_top_route_checkpoints.json"))
        last = json.loads(report("npu_top_route_checkpoints.json"))
        self.assertEqual(first["input_hash"], last["input_hash"])
        self.assertEqual(last["status"], "complete")
        for entry in json.loads(report("npu_top_route.commit.json"))["engine_logs"]:
            self.assertEqual(entry["returncode"], 0)
            self.assertEqual(self.raw["stages/" + entry["script_name"] + ".gz"],
                             entry["script_sha256"])
        for key in (RTL, self.record["synthesis"], "verification/tests/test_bitexact.py"):
            self.assertEqual(sha256(ROOT / key), inputs[key])
        for key in ("closure.json", "cts.json"):
            self.assertEqual(stored[key], inputs["flow/build/" + key])
        for name in ("npu_top.def", "npu_top.gds", "npu_top.v", "npu_top.spef", "npu_top_route.odb"):
            self.assertEqual(self.raw[name + ".gz"], inputs["flow/build/par/" + name])
        synth = read(ROOT / self.record["synthesis"])
        self.assertEqual(synth["synthesis"]["netlist_sha256"], self.raw["stages/npu_top.v.gz"])
        self.assertEqual(inputs["flow/build/synth/npu_top.v"], self.raw["stages/npu_top.v.gz"])
        original = read(ROUTE / "record.json")
        for path, digest in synth["source_sha256"].items():
            self.assertEqual(inputs[path], digest)
            self.assertEqual(original["input_sha256"][path], digest)
        self.assertEqual(self.request["macros"], read(HERE / "place-and-route.json")["macros"])
        self.assertEqual(self.request["constraints"]["clock_period_ns"], 10)
        self.assertEqual(read(RUN / "cts.json"), dict(self.request, target_stage="cts",
                                                     max_antenna_repair_iterations=4))
        self.assertEqual(self.request["max_antenna_repair_iterations"], 7)

    def test_route(self):
        response = json.loads(report("par-response.json"))
        self.assertEqual((response["status"], response["stage_reached"]), ("ok", "route"))
        self.assertTrue(self.request["power"]["require_connected_supplies"])
        power = response["power"]
        self.assertTrue(power["pdn"])
        for key in ("unconnected_supplies", "crossed_supplies"):
            self.assertEqual(power[key]["count"], 0)
        complete = response["congestion"]["completeness"]
        self.assertEqual((complete["signal_net_count"], complete["unrouted_net_count"]),
                         (63186, 0))
        pins = complete["pin_connectivity"]
        self.assertEqual(pins["open_nets"], [])
        access = read(CHECK / "gds-power.json")["skipped_signals"]
        self.assertEqual(access["nets"], len(pins["unresolved_nets"]))
        self.assertEqual(access["terminals"], 2883)
        self.assertEqual(access["disconnected"], {})
        self.assertEqual(access["nets"] + pins["checked_net_count"],
                         pins["workload"]["routed_signal_net_count"])
        self.assertEqual(access["unresolved_per_instance"],
                         {m["instance"].replace("\\", ""): 360 for m in self.request["macros"]})
        log = report("stages/route.log")
        failures = report("guide-failure/stdout.log")
        signals = re.findall(r"^\[ERROR DRT-0218\] Guide is not connected to design for net (\S+)$",
                             failures, re.M)
        self.assertEqual(len(set(signals)), 42)
        self.assertIn("Rebuilt 42 local guide pairs", log)
        repair = "repair_local_guides {" + " ".join("{" + n + "}" for n in sorted(signals)) + "}"
        self.assertIn(repair, report("stages/pnr_npu_top_route.tcl").splitlines())
        self.assertIn("KLT_ROUTING_COMPLETENESS signal_nets=63186 unrouted=0\n", log)
        self.assertEqual(report("npu_top_route_drc.rpt").strip(), "")
        metrics = json.loads(report("npu_top_route_metrics.json"))
        self.assertEqual(metrics["route__drc_errors"], 0)
        self.assertEqual(response["route_drc_violation_count"], 0)
        self.assertNotIn("(VIOLATED)", report("npu_top_route_antenna.rpt"))
        for key in ("antenna_violation_count", "antenna_violation_entry_count"):
            self.assertEqual(response[key], 0)
        for kind in ("net", "pin"):
            self.assertEqual(re.findall(r"Found (\d+) " + kind + " violations", log)[-1], "0")

    def test_merged_layout(self):
        hierarchy = read(RUN / "hierarchy.json")
        self.assertEqual(hierarchy.pop("sha256"), self.raw["npu_top.gds.gz"])
        reference = read(ROUTE / "routed-hierarchy.json")
        reference.pop("sha256")
        self.assertEqual(hierarchy, reference)
        clean = read(RUN / "gds-power.json")
        self.assertTrue(clean["passed"])
        self.assertEqual(clean["signal_nets"], 63966)
        self.assertEqual(clean["signal_shorts"], {"VDD": [], "VSS": []})
        self.assertEqual(set(clean["layers"]), {"8", "10", "30", "50", "67", "126", "134"})
        broken = read(RUN / "negative.json")
        self.assertFalse(broken["passed"])
        self.assertEqual({k: len(v) for k, v in broken["signal_shorts"].items()},
                         {"VDD": 3, "VSS": 2})

    def test_terminal_recheck(self):
        record = read(CHECK / "record.json")
        for name, digest in record["artifact_sha256"].items():
            self.assertEqual(sha256(CHECK / name), digest)
        for name, digest in record["input_sha256"].items():
            if name.startswith("flow/par/records/"):
                self.assertEqual(sha256(ROOT / name), digest)
        clean = read(CHECK / "gds-power.json")
        original = read(RUN / "gds-power.json")
        original.pop("sram_access")
        self.assertEqual({k: v for k, v in clean.items() if k != "skipped_signals"}, original)
        # Only the far terminal of this net is open, which klt never checked.
        broken = read(CHECK / "open.json")
        self.assertFalse(broken["passed"])
        self.assertEqual(broken["skipped_signals"].pop("disconnected"),
                         {"sram_net_24277": ["sram_buf_24277/A"]})
        clean["skipped_signals"].pop("disconnected")
        self.assertEqual(dict(broken, passed=True), clean)

    def test_guide_repair_is_bound_to_checkpoint(self):
        # The scoped repair reproduces the guides used for the final route.
        dumps = [gzip.decompress((CHECK / f"guides-{name}-script.txt.gz").read_bytes())
                 for name in ("archived", "checked")]
        self.assertEqual(*dumps)
        self.assertEqual(len({line.split()[1] for line in dumps[0].splitlines()}), 42)

        generated = ["read_db pass_0.odb", "repair_antennas sg13g2_antennanp",
                     "detailed_route", "repair_antennas sg13g2_antennanp", "detailed_route"]
        scripts = types.SimpleNamespace(_stage_script_lines=lambda **kwargs: list(generated))
        par = types.SimpleNamespace()
        stubs = {"klayout_tools": types.SimpleNamespace(place_and_route=par),
                 "klayout_tools.place_and_route": par,
                 "klayout_tools.cli": types.SimpleNamespace(main=None),
                 "klayout_tools.place_and_route_script": scripts}
        with patch.dict(sys.modules, stubs), tempfile.TemporaryDirectory() as folder:
            sys.modules.pop("route", None)
            import route
            sys.modules.pop("route")

            def repairs(path, start):
                lines = route.stage_lines(stage="route", route_from_pass=start, checkpoint_in=path)
                self.assertEqual(lines.count("balance_diodes"), 2)
                return [(lines[i - 3:i], line) for i, line in enumerate(lines)
                        if line.startswith("repair_local_guides ")]

            other = Path(folder, "other.odb")
            other.write_bytes(b"another pass 0")
            self.assertEqual(repairs(other, 0), [])
            archived = Path(folder, "archived.odb")
            archived.write_bytes(gzip.decompress(
                (RUN / "pass0/npu_top_route_pass_0.odb.gz").read_bytes()))
            self.assertEqual(repairs(archived, 1), [])
            (before, command), = repairs(archived, 0)
            self.assertEqual(before, [generated[1], "balance_diodes",
                                      "global_route -verbose -critical_nets_percentage 5"])
            self.assertIn(command, report("stages/pnr_npu_top_route.tcl").splitlines())

    def test_power_and_open_control(self):
        intact = read(RUN / "power/endpoints.json")
        self.assertTrue(intact["passed"])
        for rail in ("VDD", "VSS"):
            self.assertTrue(intact["stack"][rail]["complete"])
        self.assertEqual(intact["control_vias_removed"], 288)
        expected = [(macro["instance"], pin, rail, count, count, 0, True)
                    for macro in self.request["macros"]
                    for pin, rail, count in [("VDD!", "VDD", 40), ("VDDARRAY!", "VDD", 32),
                                             ("VSS!", "VSS", 40)]]
        self.assertCountEqual([(e["instance"], e["pin"], e["net"], e["metal4_figures"],
                                e["reached"], e["crossed"], e["connected"])
                               for e in intact["endpoints"]], expected)
        broken = read(RUN / "power/open.json")
        self.assertFalse(broken["passed"])
        fault, = [e for e in broken["endpoints"] if not e["connected"]]
        self.assertEqual(fault["instance"], self.request["macros"][0]["instance"])
        self.assertEqual((fault["pin"], fault["net"], fault["metal4_figures"], fault["reached"]),
                         ("VDDARRAY!", "VDD", 32, 0))
        self.assertIn("Unconnected instance " + fault["instance"] + "/VDDARRAY!",
                      report("power/open-VDD.log"))
        for variant in ("intact", "open"):
            log = report(f"power/{variant}-bindings.log").splitlines()
            self.assertIn("KLT_UNCONNECTED_SUPPLY_COUNT 0", log)
            self.assertIn("KLT_CROSSED_SUPPLY_COUNT 0", log)
            for rail in ("VDD", "VSS"):
                if (variant, rail) != ("open", "VDD"):
                    self.assertIn(f"All shapes on net {rail} are connected.",
                                  report(f"power/{variant}-{rail}.log"))

    def test_same_route_timing(self):
        sdc = (RUN / "timing/npu_top.sdc").read_text()
        self.assertIn("create_clock -name clk -period 10.0000", sdc)
        self.assertIn("set_clock_uncertainty 0.0000 clk", sdc)
        self.assertIn("set_propagated_clock", sdc)
        self.assertIn("set_input_delay 2.0000", sdc)
        self.assertIn("set_output_delay 2.0000", sdc)
        self.assertNotRegex(sdc, "set_(false|multicycle)_path")
        self.assertEqual(sdc.replace("-period 10.0000", "-period 20.0000"),
                         (RUN / "timing-50/npu_top.sdc").read_text())
        for folder, period in (("timing", 10), ("timing-50", 20)):
            expected = read(RUN / folder / "summary.json")
            for corner in ("slow", "typ", "fast"):
                with self.subTest(period=period, corner=corner):
                    log = report(f"{folder}/{corner}.log")
                    self.assertIn(f"Timing reports complete for {corner}", log)
                    self.assertIn(f"Propagated period: {period} ns", log)
                    self.assertIn("Constrained register/macro data pins: 10166\n", log)
                    result = timing.summarize(log, period)
                    self.assertEqual(result, expected[corner])
                    self.assertEqual(result["clock_pins"], 4467 + 8)
                    self.assertFalse(result["missing_propagation"])
                    self.assertFalse(any(result["violations"].values()))
                    self.assertGreaterEqual(result["hold_slack_ns"], 0)
                    self.assertEqual(result["hold_tns_ns"], 0)
                    if (period, corner) == (10, "slow"):
                        self.assertLess(result["setup_slack_ns"], 0)
                        self.assertLess(result["setup_tns_ns"], 0)
                    else:
                        self.assertGreaterEqual(result["setup_slack_ns"], 0)
                        self.assertEqual(result["setup_tns_ns"], 0)

    def test_replay_at_both_netlist_levels(self):
        for folder, source, export in [("post-synthesis", "synth", "stages/npu_top.v.gz"),
                                       ("simulation", "par", "npu_top.v.gz")]:
            path = RUN / folder
            summary = read(path / "summary.json")
            runs = [read(path / f"{rid}.json") for rid in summary["runs"]]
            self.assertEqual(simulate.summarize(runs), summary)
            self.assertCountEqual(summary["executed"] + summary["skipped"], suite_names())
            self.assertEqual((summary["tests"], summary["failures"]), (23, 0))
            self.assertEqual(summary["source_sha256"][f"flow/build/{source}/npu_top.v"],
                             self.raw[export])
            for run in runs:
                self.assertTrue(run["netlist_sources"])
                self.assertEqual(run["parameters"], {"ARRAY_N": "8"})
                self.assertEqual(run["test_module"], "test_bitexact")
        rtl = read(ROOT / RTL)
        self.assertTrue(rtl["passed"])
        self.assertCountEqual(rtl["executed"], summary["executed"] + simulate.SKIPS[4:])
        self.assertCountEqual(rtl["skipped"], simulate.SKIPS[:4])
