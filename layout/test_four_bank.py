"""Offline checks on the verification receipts for the original and filled GDS."""
import gzip
import hashlib
import json
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import batch
import drc
import lvs as lvs_py
import receipt
import well_ties

from flow.par import simulate, timing

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "flow/par/records"
ROUTE = RECORDS / "20270101T143424Z"
ORIGINAL = RECORDS / "20270101T184906Z"
FILLED = RECORDS / "20270101T191111Z"
FOLLOW_UP = RECORDS / "20270101T213035Z"
BATCH = RECORDS / "20270101T221140Z"
MAXIMAL = RECORDS / "20270101T235330Z"
SITES = {(x, y) for x in (64.08, 773.52, 1023.12, 1732.56) for y in (438.09, 1670.37)}


def read(path):
    if path.suffix == ".gz":
        with gzip.open(path) as stream:
            return json.load(stream)
    return json.loads(path.read_bytes())


def digest(path, opener=open):
    with opener(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class FourBank(unittest.TestCase):
    def test_artifacts(self):
        for root in (ORIGINAL, FILLED, FOLLOW_UP, BATCH, MAXIMAL):
            record = read(root / "record.json")
            if root in (FOLLOW_UP, BATCH, MAXIMAL):
                parent = FILLED / "record.json"
                self.assertEqual(ROOT / record["implementation"], parent)
                self.assertEqual(record["implementation_sha256"], digest(parent))
                self.assertEqual(record["exports"], read(parent)["exports"])
            else:
                self.assertEqual(ROOT / record["route_record"], ROUTE / "record.json")
                self.assertEqual(record["route_record_sha256"], digest(ROUTE / "record.json"))
            stored = record["artifact_sha256"]
            raw = record["uncompressed_sha256"]
            self.assertEqual(stored.keys(), {p.relative_to(root).as_posix() for p in root.rglob("*")
                                             if p.is_file() and p != root / "record.json"})
            self.assertEqual(raw.keys(), {name for name in stored if name.endswith(".gz")})
            for name, sha in stored.items():
                with self.subTest(file=name):
                    self.assertEqual(digest(root / name), sha)
                    if name in raw:
                        self.assertEqual(digest(root / name, gzip.open), raw[name])
            for name in ("npu_top.gds", "npu_top.def", "npu_top.v", "npu_top.spef"):
                archive = ROUTE if root == ORIGINAL or name == "npu_top.v" else FILLED
                self.assertEqual(record["exports"][name], digest(archive / (name + ".gz"), gzip.open))

    def deck(self, directory, name, gds):
        data = read(directory / f"{name}.json.gz")
        provenance = data["provenance"]
        self.assertEqual(provenance["input"]["content_hash"], "sha256:" + gds)
        self.assertEqual(provenance["pdk"]["version"], "git:" + read(ROUTE / "record.json")["pdk"]["commit"])
        for artifact in ("report.lyrdb", "deck-stdout.log"):
            self.assertEqual(data["deck_artifacts"]["files"][artifact]["sha256"],
                             "sha256:" + digest(directory / name / (artifact + ".gz"), gzip.open))
        return data

    def test_original_density(self):
        gds = read(ROUTE / "record.json")["uncompressed_sha256"]["npu_top.gds.gz"]
        data = self.deck(ORIGINAL / "drc", "density", gds)
        self.assertEqual(data["status"], "violations")
        self.assertFalse(drc.covered(data))
        self.assertEqual(data["violation_count"], 66)
        counts = Counter(marker["rule"] for marker in data["violations"])
        self.assertEqual(counts, data["rule_counts"])
        self.assertEqual(counts, {"AFil.g": 1, "TM1.c": 1, "TM2.c": 1,
                                  **{f"M{i}.j": 1 for i in range(1, 6)},
                                  "M2Fil.h": 16, "M3Fil.h": 10, "M4Fil.h": 16, "M5Fil.h": 16})
        for marker in data["violations"]:
            self.assertEqual(marker["cell"], "npu_top")
            box = marker["bbox"]
            # The local windows extend beyond a 685.49 µm SRAM.
            self.assertGreater(box["right"] - box["left"], 685490)

    def test_filled_density(self):
        gds = digest(FILLED / "npu_top.gds.gz", gzip.open)
        hierarchy = read(FILLED / "hierarchy.json")
        self.assertEqual(hierarchy["sha256"], gds)
        self.assertEqual(hierarchy, dict(read(ROUTE / "hierarchy.json"), sha256=gds))
        checked = set()
        for level, count in [("low", 29), ("high", 23)]:
            data = self.deck(FILLED / "drc" / level, "density", gds)
            self.assertTrue(drc.covered(data))
            self.assertEqual(data["status"], "clean")
            self.assertEqual(data["violation_count"], 0)
            self.assertEqual(data["violations"], [])
            self.assertEqual(len(data["coverage"]["checked"]), count)
            checked.update(data["coverage"]["checked"])
            control = data["negative_control"]
            self.assertEqual(control["status"], "passed")
            self.assertGreater(control["violation_count"], 0)
            self.assertEqual(set(control["rules_found"]), set(control["expected_categories"]))
        self.assertEqual(len(checked), 37)

    def test_native_databases(self):
        data = self.deck(FILLED / "drc", "main", read(FILLED / "hierarchy.json")["sha256"])
        self.assertTrue(drc.covered(data))
        self.assertEqual((data["status"], data["violation_count"]), ("clean", 0))
        for deck in ("main", "antenna"):
            with gzip.open(FILLED / "drc" / deck / "report.lyrdb.gz") as stream:
                db = ET.parse(stream)
            self.assertEqual(db.findtext("top-cell"), "npu_top")
            names = sorted(node.text for node in db.findall(".//categories/category/name"))
            self.assertEqual(names, (drc.HERE / f"categories/{deck}.txt").read_text().splitlines())
            self.assertIsNotNone(db.find("items"))
            self.assertEqual(db.findall("items/item"), [])

    def test_grid_and_timing(self):
        with gzip.open(FILLED / "check3.log.gz", "rt") as stream:
            log = stream.read()
        self.assertIn("design_is_routed: 1", log)
        self.assertIn("Found 0 pin violations.", log)
        self.assertIn("Found 0 net violations.", log)
        self.assertNotIn("[ERROR", log)
        for name in ("check_antenna.rpt.gz", "check_drc.rpt.gz"):
            self.assertEqual(gzip.decompress((FILLED / name).read_bytes()), b"")
        # The independently replayed endpoint, fault and timing reports
        # agree with the #15 results checked in flow/par/test_closure.py.
        for name in ("power/endpoints.json", "power/open.json", "timing/summary.json",
                     "timing-50/summary.json"):
            self.assertEqual(read(FILLED / name), read(ROUTE / name))
        for directory, period in (("timing", 10), ("timing-50", 20)):
            summary = read(FILLED / directory / "summary.json")
            for corner in ("slow", "typ", "fast"):
                with gzip.open(FILLED / directory / f"{corner}.log.gz", "rt") as stream:
                    self.assertEqual(timing.summarize(stream.read(), period), summary[corner])
        with gzip.open(FILLED / "npu_top.spef.gz") as a, gzip.open(ROUTE / "npu_top.spef.gz") as b:
            def content(stream):
                result = hashlib.sha256()
                for line in stream:
                    if not line.startswith(b"*DATE "):
                        result.update(line)
                return result.digest()

            self.assertEqual(content(a), content(b))

    def test_routed_simulation(self):
        summary = read(FILLED / "simulation/summary.json")
        runs = [read(FILLED / "simulation" / f"{run}.json") for run in summary["runs"]]
        self.assertEqual(simulate.summarize(runs), summary)
        original = read(ROUTE / "simulation/summary.json")
        for key in ("executed", "skipped", "tests", "failures"):
            self.assertEqual(summary[key], original[key])
        self.assertEqual(sorted(summary["source_sha256"].values()),
                         sorted(original["source_sha256"].values()))
        self.assertEqual(summary["source_sha256"]["flow/build/verify/export/npu_top.v"],
                         digest(ROUTE / "npu_top.v.gz", gzip.open))

    def test_skipped_terminals_and_injected_open(self):
        report = read(FILLED / "pin-audit.json.gz")
        for name in ("npu_top.gds", "npu_top.def"):
            self.assertEqual(report["input_sha256"][name], read(FILLED / "record.json")["exports"][name])

        def audit(data):
            result = data["congestion"]["completeness"]["pin_connectivity"]
            result.pop("elapsed_s")
            for key in ("def_bytes", "gds_bytes"):
                result["workload"].pop(key)
            return result

        self.assertEqual(audit(report), audit(read(ROUTE / "par-response.json.gz")))
        for name in ("gds-power.json", "open.json"):
            self.assertEqual(read(FILLED / name), read(RECORDS / "20270101T154353Z" / name))

    def test_batch_checks(self):
        klt = read(ROOT / "layout/toolchain.json")["klt_last_verified_commit"]
        pdk = read(ROOT / "flow/pdk/pins.json")["commit"]
        for root, names in ((BATCH, {"antenna", "maximal", "lvs", "erc"}), (MAXIMAL, {"maximal"})):
            record = read(root / "record.json")
            self.assertEqual(set(record["jobs"]), names)
            for name, job in record["jobs"].items():
                with self.subTest(record=root.name, check=name):
                    result = receipt.verdict(root, name)
                    self.assertEqual(record["checks"][name],
                                     {"passed": receipt.passed(name, result), "result": result})
                    if job["check_status"] is None:
                        # Nothing was collected from this job. The check stays open.
                        self.assertEqual(record["checks"][name], {"passed": False, "result": None})
                        continue
                    # Every job staged the recorded exports with the pinned tools.
                    self.assertEqual(job["exports"], {key: record["exports"][key] for key in batch.EXPORTS})
                    self.assertTrue(job["tools"]["klt"].endswith("+g" + klt[:12]))
                    self.assertEqual(job["tools"]["pdk_commit"], pdk)
                    self.assertEqual(job["tools"]["klayout_native"], "KLayout 0.30.12")
        # The earlier record saw the maximal job running. The later one holds its result.
        earlier, later = (read(root / "record.json")["jobs"]["maximal"] for root in (BATCH, MAXIMAL))
        self.assertEqual((earlier["job"], earlier["state"], earlier["check_status"]),
                         (later["job"], "running", None))
        self.assertEqual((later["state"], later["check_status"]), ("failed", "failed"))

    def test_batch_antenna(self):
        record = read(BATCH / "record.json")
        data = self.deck(BATCH / "drc", "antenna", record["exports"]["npu_top.gds"])
        self.assertTrue(drc.covered(data))
        self.assertEqual((data["status"], data["violation_count"], data["violations"]), ("clean", 0, []))
        self.assertEqual(len(data["coverage"]["checked"]), 31)
        self.assertEqual(record["jobs"]["antenna"]["state"], "done")
        self.assertTrue(record["checks"]["antenna"]["passed"])

    def test_well_tie_markers(self):
        report = read(BATCH / "nwd/sites.json")
        self.assertEqual(report["markers"], 8)
        self.assertEqual({tuple(site["nwell_corner_um"]) for site in report["sites"]}, SITES)
        for site in report["sites"]:
            # An N-well tie inside the well at the NW.e enclosure. The
            # deck measures from the well corner across well area.
            self.assertEqual((site["corner_to_nactiv_um"], site["min_nwell_enclosure_of_strip_um"]),
                             (0.24, 0.24))
            self.assertEqual((site["nactiv_strips"], site["nactiv_area_outside_nwell_um2"]), (1, 0))
            self.assertEqual((site["thick_gate_oxide_shapes"], site["sram_marker_shapes"]), (0, 0))
        # One site, clipped. Only NW.d differs after the NWell extension.
        counts = {}
        for name in ("clip-maximal", "patched-maximal", "clip-main", "patched-main"):
            data = read(BATCH / f"nwd/{name}.json.gz")
            self.assertTrue(drc.covered(data))
            counts[name] = data["rule_counts"]
        self.assertEqual(counts["clip-maximal"].pop("NW.d"), 1)
        self.assertEqual(counts["clip-maximal"], counts["patched-maximal"])
        self.assertNotIn("NW.d", (drc.HERE / "categories/main.txt").read_text().splitlines())
        self.assertEqual(counts["clip-main"], counts["patched-main"])

    def test_batch_connectivity(self):
        record = read(BATCH / "record.json")
        lvs = read(BATCH / "lvs/lvs.json.gz")
        extract = read(BATCH / "lvs/extract.json.gz")
        self.assertEqual(extract["netlist_sha256"], digest(BATCH / "lvs/extracted.spice.gz", gzip.open))
        self.assertEqual((extract["status"], extract["device_count"], extract["net_count"]),
                         ("extracted", 0, 63968))
        sram, = (cell for cell in extract["abstracted_cells"] if cell["cell"] == lvs_py.SRAM)
        self.assertEqual((sram["instance_count"], sram["pin_count"]), (4, 383))
        power = lvs["power_connectivity"]
        self.assertEqual((lvs["status"], power["status"], lvs["error_count"]), ("match", "match", 0))
        self.assertEqual((power["unchecked_expected_pins"], power["excluded_pins"], power["findings"]),
                         ([], [], []))
        self.assertEqual(power["expected_nets"], read(ROOT / "layout/lvs.json")["options"]
                         ["power_connectivity"]["expected_nets"])
        self.assertEqual(lvs["reference_conversion"]["form"], "gate-level-verilog")
        # Disclosed limits: only warnings, and 32 outputs compared as internal nets.
        self.assertEqual({item["severity"] for item in lvs["mismatches"]}, {"warning"})
        self.assertEqual(lvs["category_counts"], {"topology.power_only_pruned": 1,
                                                  "topology.top_level_pins_anchored": 1,
                                                  "topology.reference_port_alias_joined": 32})
        promotion = extract["def_pin_promotion"]
        self.assertEqual((promotion["declared"], promotion["promoted"], len(promotion["unmatched"])),
                         (94, 62, 32))
        self.assertTrue(all(name.startswith("u_host.wb_dat_o") for name in promotion["unmatched"]))
        self.assertEqual(lvs["pin_set_difference"]["layout_only_pins"], ["VDD", "VSS"])
        self.assertEqual(lvs["body_verification"]["status"], "unchecked")
        self.assertTrue(record["checks"]["lvs"]["passed"])

        erc = read(BATCH / "erc/erc.json.gz")
        self.assertTrue(batch.erc_clean(erc))
        self.assertEqual((erc["erc_status"], erc["erc_finding_count"], erc["findings_only"]),
                         ("clean", 0, True))
        self.assertEqual({net["name"]: (net["matched_islands"], net["expected_islands"])
                          for net in erc["nets"]}, dict.fromkeys(batch.ERC_NETS, (1, 1)))
        self.assertEqual([group["island_count"] for group in erc["same_net_groups"]], [1, 1])
        self.assertEqual(erc["erc_coverage"]["skipped"], [])
        self.assertEqual(erc["erc_coverage"]["unknown"], [])
        # klt exits 4 here. The job counted that as a failure at the submitted commit.
        job = record["jobs"]["erc"]
        self.assertEqual(([run["exit"] for run in job["runs"]], job["check_status"]),
                         ([batch.ERC_EXIT], "failed"))
        self.assertEqual(erc["status"], "not_checked")
        self.assertTrue(record["checks"]["erc"]["passed"])

    def test_batch_maximal(self):
        record = read(MAXIMAL / "record.json")
        data = self.deck(MAXIMAL / "drc", "maximal", record["exports"]["npu_top.gds"])
        # Every category ran. The markers leave the deck verdict open.
        self.assertTrue(drc.covered(data))
        self.assertEqual(len(data["coverage"]["checked"]), 272)
        self.assertEqual((data["status"], data["violation_count"]), ("violations", 11))
        self.assertEqual(data["rule_counts"], {"NW.d": 8, "M2.c1": 3})
        self.assertFalse(record["checks"]["maximal"]["passed"])
        with gzip.open(MAXIMAL / "drc/maximal/report.lyrdb.gz") as stream:
            database = ET.parse(stream)
        names = sorted(node.text for node in database.findall(".//categories/category/name"))
        self.assertEqual(names, (drc.HERE / "categories/maximal.txt").read_text().splitlines())
        self.assertEqual(len(database.findall("items/item")), 11)
        # Macro findings: one per row decoder variant, inside an SRAM outline.
        macro = [marker for marker in data["violations"] if marker["rule"] == "M2.c1"]
        self.assertEqual({marker["cell"].partition(":")[0] for marker in macro}, {"RM_IHPSG13_2P_ROWDEC8"})
        self.assertEqual(len({marker["cell"] for marker in macro}), 3)
        self.assertEqual([marker["placement_count"] for marker in macro], [2, 2, 2])
        outlines = [(x, y, x + 685490, y + 385370) for x in (75840, 1034880) for y in (39690, 1271970)]
        for marker in macro:
            box = marker["top_bbox"]
            self.assertTrue(any(left <= box["left"] and box["right"] <= right
                                and bottom <= box["bottom"] and box["top"] <= top
                                for left, bottom, right, top in outlines))
        # Block findings: the measured row-end sites.
        self.assertEqual({marker["cell"] for marker in data["violations"] if marker["rule"] == "NW.d"},
                         {"npu_top"})
        found = well_ties.markers(MAXIMAL / "drc/maximal/report.lyrdb.gz")
        self.assertEqual({min(well, key=lambda point: abs(point[1] - activ[0][1]))
                          for _, well, activ in found}, SITES)
