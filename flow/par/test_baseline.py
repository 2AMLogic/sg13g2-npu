"""Offline checks of the failed four-SRAM checkpoint. No build tree required."""
import ast
import gzip
import hashlib
import itertools
import json
import unittest
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import simulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CTS = HERE / "records/20270101T074806Z"
ROUTE = HERE / "records/20270101T083330Z"
LAYOUT = HERE / "records/20270101T085543Z"
SUITE = ROOT / "verification/tests/test_bitexact.py"


def read(path):
    return json.loads(path.read_text())


def sha256(path, opener=open):
    with opener(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def suite_names():
    """Expand the pinned suite's literal cocotb parameters without a simulator."""
    for fn in ast.parse(SUITE.read_text()).body:
        if not isinstance(fn, ast.AsyncFunctionDef) or not fn.name.startswith("test_"):
            continue
        params = {}
        for decorator in fn.decorator_list:
            if ast.unparse(decorator.func) == "cocotb.parametrize":
                params = {kw.arg: ast.literal_eval(kw.value) for kw in decorator.keywords}
        for values in itertools.product(*params.values()):
            yield fn.name + "".join(f"/{k}={v}" for k, v in zip(params, values))


class Archive(unittest.TestCase):
    def test_stored_and_decompressed_files(self):
        # Start from a fixed index, never a glob that would miss a deleted run.
        index = read(HERE / "baseline.json")
        stored = index["stored_sha256"].copy()
        for name in index["stored_sha256"]:
            if name.endswith("/record.json"):
                path = Path(name)
                for item, digest in read(ROOT / path).get("artifact_sha256", {}).items():
                    stored[str(path.parent / item)] = digest
        raw = index["uncompressed_sha256"]
        self.assertEqual(set(raw), {name for name in stored if name.endswith(".gz")})
        for name, digest in stored.items():
            with self.subTest(file=name):
                self.assertEqual(sha256(ROOT / name), digest)
                if name in raw:
                    self.assertEqual(sha256(ROOT / name, gzip.open), raw[name])

    def test_request_to_layout(self):
        cts = read(CTS / "record.json")
        route = read(ROUTE / "record.json")
        layout = read(LAYOUT / "record.json")
        request = CTS / cts["request"]
        self.assertEqual(ROOT / route["implementation"], request)
        self.assertEqual(read(request), dict(read(HERE / "place-and-route.json"),
                                            route_detailed_iterations=3,
                                            max_antenna_repair_iterations=0))
        synthesis = read(CTS / "synthesis.json")
        for name, digest in synthesis["source_sha256"].items():
            self.assertEqual(sha256(ROOT / name), digest, name)
        for record in (cts, route):
            self.assertEqual(record["input_sha256"]["flow/build/distributed.json"], sha256(request))
            self.assertEqual(record["input_sha256"]["flow/build/synth/npu_top.v"],
                             synthesis["synthesis"]["netlist_sha256"])
        self.assertEqual(ROOT / layout["route_record"], ROUTE / "record.json")
        self.assertEqual(layout["route_record_sha256"], sha256(ROUTE / "record.json"))
        raw = read(HERE / "baseline.json")["uncompressed_sha256"]
        for suffix in ("def", "gds", "v", "spef"):
            name = f"npu_top.{suffix}"
            digest = raw[str(ROUTE.relative_to(ROOT) / (name + ".gz"))]
            for record in (route, layout):
                self.assertEqual(record["input_sha256"]["flow/build/par/" + name], digest, name)
        gds = layout["input_sha256"]["flow/build/par/npu_top.gds"]
        self.assertEqual(read(ROUTE / "routed-hierarchy.json")["sha256"], gds)
        self.assertEqual(read(LAYOUT / "curated-partial.json")["gds_sha256"], gds)

    def test_router_counts(self):
        with gzip.open(ROUTE / "npu_top_route_drc.rpt.gz", "rt") as stream:
            markers = stream.read().split("violation type: ")[1:]
        self.assertEqual(Counter(m.splitlines()[0] for m in markers),
                         {"Short": 387, "Metal Spacing": 364, "Recheck": 9, "Cut Short": 2})
        supply = {str(i) for i, m in enumerate(markers, 1)
                  if m.startswith("Short\n") and {"net:VDD", "net:VSS"}.intersection(m.split())}
        overlaps = [line.split() for line in (LAYOUT / "shorts.txt").read_text().splitlines()]
        self.assertEqual({row[0] for row in overlaps}, supply)
        self.assertEqual((len(supply), len({row[7] for row in overlaps}),
                          len({row[5] for row in overlaps})), (9, 5, 4))
        with gzip.open(ROUTE / "npu_top_route_metrics.json.gz") as stream:
            metrics = json.load(stream)
        self.assertEqual(metrics["route__drc_errors__iter:3"], len(markers))
        self.assertEqual(metrics["route__drc_errors"], 761)
        # The antenna report also prints pins without a violating ratio.
        hits = []
        with gzip.open(ROUTE / "npu_top_route_antenna.rpt.gz", "rt") as stream:
            for line in stream:
                if line.startswith("Net:"):
                    net = line.split()[1]
                elif line.lstrip().startswith("Pin:"):
                    pin = line.split()[1]
                elif "(VIOLATED)" in line:
                    hits.append((net, pin))
        self.assertEqual((len(hits), len({n for n, _ in hits}), len({p for _, p in hits})),
                         (238, 182, 198))

    def test_physical_open_with_intact_bindings(self):
        power = ROUTE / "power"
        intact = read(power / "endpoints.json")
        broken = read(power / "open.json")
        self.assertTrue(intact["passed"])
        self.assertEqual(len(intact["endpoints"]), 12)
        self.assertEqual(sum(e["reached"] for e in intact["endpoints"]), 448)
        self.assertEqual(intact["control_vias_removed"], 288)
        self.assertFalse(broken["passed"])
        fault, = [e for e in broken["endpoints"] if not e["connected"]]
        self.assertEqual(fault["instance"], read(CTS / "distributed.json")["macros"][0]["instance"])
        self.assertEqual((fault["pin"], fault["net"], fault["metal4_figures"], fault["reached"]),
                         ("VDDARRAY!", "VDD", 32, 0))
        self.assertIn("Unconnected instance " + fault["instance"] + "/VDDARRAY!",
                      (power / "open-VDD.log").read_text())
        for variant in ("intact", "open"):
            log = (LAYOUT / f"{variant}-bindings.log").read_text().splitlines()
            self.assertIn("KLT_UNCONNECTED_SUPPLY_COUNT 0", log)
            self.assertIn("KLT_CROSSED_SUPPLY_COUNT 0", log)

    def test_partial_layout_checks(self):
        curated = read(LAYOUT / "curated-partial.json")
        self.assertEqual((len(curated["checked"]), len(curated["not_completed"])), (3, 65))
        counts = curated["rule_counts"]["nwell.enclosing.pactiv.1"]
        self.assertEqual(counts["total"], 139264)
        self.assertEqual(sum(counts["sram_source_paths_by_bank"].values()), counts["total"])
        with gzip.open(LAYOUT / "density.lyrdb.gz") as stream:
            items = ElementTree.parse(stream).findall("./items/item")
        self.assertEqual(len(items), 59)
        self.assertEqual({item.findtext("cell") for item in items}, {"npu_top"})


class FunctionalReplay(unittest.TestCase):
    def setUp(self):
        self.summary = read(CTS / "simulation/summary.json")
        self.runs = [read(CTS / f"simulation/{rid}.json") for rid in self.summary["runs"]]

    def test_receipts_against_suite_and_routed_verilog(self):
        route = read(ROUTE / "record.json")
        self.assertEqual(sha256(SUITE), route["input_sha256"][str(SUITE.relative_to(ROOT))])
        self.assertEqual(simulate.summarize(self.runs), self.summary)
        self.assertCountEqual(self.summary["executed"] + self.summary["skipped"], suite_names())
        self.assertEqual((self.summary["tests"], self.summary["failures"]), (23, 0))
        netlist = "flow/build/distributed-cts/npu_top.v"
        digest = self.summary["source_sha256"][netlist]
        self.assertEqual(sha256(CTS / "npu_top.cts.v.gz", gzip.open), digest)
        self.assertEqual(sha256(ROUTE / "npu_top.v.gz", gzip.open), digest)
        for run in self.runs:
            self.assertTrue(run["netlist_sources"])
            self.assertEqual(run["parameters"], {"ARRAY_N": "8"})
            self.assertEqual(run["test_module"], "test_bitexact")
            self.assertIn(netlist, run["sources"])

    def test_missing_case(self):
        self.runs[-1]["executed"].pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            simulate.summarize(self.runs)

    def test_duplicate_with_same_count(self):
        cases = self.runs[-1]["executed"]
        cases[0] = cases[1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            simulate.summarize(self.runs)

    def test_unexpected_skip_in_one_run(self):
        self.runs[0]["skipped"][0] = "test_unexpected"
        with self.assertRaisesRegex(ValueError, "skips"):
            simulate.summarize(self.runs)

    def test_byte_mismatch(self):
        self.runs[0]["results"]["workload:mm-fc"]["mismatches"] = 1
        with self.assertRaisesRegex(ValueError, "mismatch"):
            simulate.summarize(self.runs)
