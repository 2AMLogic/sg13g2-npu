"""Offline checks on the verification receipts for the original and filled GDS."""
import gzip
import hashlib
import json
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import drc

from flow.par import simulate, timing

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "flow/par/records"
ROUTE = RECORDS / "20270101T143424Z"
ORIGINAL = RECORDS / "20270101T184906Z"
FILLED = RECORDS / "20270101T191111Z"
FOLLOW_UP = RECORDS / "20270101T213035Z"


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
        for root in (ORIGINAL, FILLED, FOLLOW_UP):
            record = read(root / "record.json")
            if root == FOLLOW_UP:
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
