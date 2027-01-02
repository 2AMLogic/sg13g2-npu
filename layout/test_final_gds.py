"""Check the NWell strips, the restored macro records and the GDS they produced."""
import contextlib
import gzip
import hashlib
import io
import json
import struct
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

import batch
import drc
import lvs
import m2c1
import macro_stream
import receipt
import well_ties

# The archive tests run without the klayout module. The geometry tests need it.
try:
    from klayout import db
    import well_patch
except ImportError:
    db = well_patch = None

ROOT = Path(__file__).resolve().parents[1]
FINAL = batch.IMPLEMENTATION
VERIFIED = batch.RECORDS / "20270102T021230Z"
PORTS = batch.RECORDS / "20270102T055648Z"
MARKERS = batch.RECORDS / "20270101T235330Z/drc/maximal/report.lyrdb.gz"
SRAM_GDS = m2c1.PDK / "libs.ref/sg13g2_sram/gds/RM_IHPSG13_2P_1024x32_c2_bm_bist.gds"
# Markers of the complete maximal deck on the four SRAMs alone with KLayout-written records.
PROXY_MARKERS = {"M2.c1": 3}
# Batch checks of the verification record that passed, and those without a verdict or with markers.
PASSED = {"main", "density", "antenna", "lvs", "erc"}
OPEN = {"maximal"}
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
        self.assertEqual(self.patch["markers_sha256"], digest(MARKERS))
        change = self.record["change"]
        self.assertEqual(change["nwell"]["strips_um"], self.patch["strips_um"])
        self.assertEqual(change["nwell"]["intermediate_gds_sha256"], self.patch["gds_sha256"])
        self.assertEqual(change["macro_records"]["macro_gds_sha256"], self.stream["macro_sha256"])

    def test_strips_cover_the_eight_marked_row_ends(self):
        self.assertEqual(self.patch["row_ends_um"], SITES)
        corners = {min(well, key=lambda point: abs(point[1] - activ[0][1]))
                   for _, well, activ in well_ties.markers(MARKERS)}
        self.assertEqual(corners, {tuple(site) for site in SITES})
        self.assertEqual(self.patch["strips_um"],
                         [[left, round(y - 0.07, 2), right, y] for y in (438.09, 1670.37)
                          for left, right in ((64.08, 773.52), (1023.12, 1732.56))])
        self.assertEqual(self.patch["separations_below_limit"], {"before": [1] * 8, "after": [0] * 8})
        self.assertEqual((self.patch["rule"], self.patch["limit_um"]), ("NW.d", 0.31))
        self.assertEqual((self.stream["macro_structures"], self.stream["structures_with_reordered_records"]),
                         (175, 160))

    @unittest.skipUnless(db, "needs the klayout module")
    def test_patch_defaults_are_the_recorded_inputs(self):
        self.assertEqual((well_patch.FILLED, well_patch.MARKERS), (batch.FILLED, MARKERS))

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


class DensityReceipt(unittest.TestCase):
    """The receipt needs both density runs, each clean, covered and with a fired control."""

    def test_both_levels_are_required(self):
        source = batch.FILLED / "drc"
        with tempfile.TemporaryDirectory() as tmp:
            shard = Path(tmp, "shard")
            files = shard / "files/flow/build/batch/density/drc"
            for level in receipt.LEVELS:
                (files / level / "density").mkdir(parents=True)
                for name in ("density.json", "density/report.lyrdb", "density/deck-stdout.log"):
                    with gzip.open(source / level / (name + ".gz")) as stream:
                        (files / level / name).write_bytes(stream.read())
            root = Path(tmp, "record")
            receipt.archive(root, "density", shard)
            for level in receipt.LEVELS:
                for name in ("density.json", "density/report.lyrdb", "density/deck-stdout.log"):
                    self.assertEqual(digest(root / "drc" / level / (name + ".gz"), gzip.open),
                                     digest(source / level / (name + ".gz"), gzip.open))
            result = receipt.verdict(root, "density")
            self.assertTrue(receipt.passed("density", result))
            self.assertEqual((result["categories_checked"], set(result["levels"])), (37, {"low", "high"}))
            for level in receipt.LEVELS:
                for change in ({"status": "violations"}, {"violation_count": 1}, {"covered": False},
                               {"control_status": "failed"}, {"control_markers": 0}):
                    broken = dict(result, levels=dict(result["levels"], **{level: dict(result["levels"][level], **change)}))
                    self.assertFalse(receipt.passed("density", broken), (level, change))
            (root / "drc/high/density.json.gz").unlink()
            partial = receipt.verdict(root, "density")
            self.assertEqual(set(partial["levels"]), {"low"})
            self.assertFalse(receipt.passed("density", partial))
            (root / "drc/low/density.json.gz").unlink()
            self.assertIsNone(receipt.verdict(root, "density"))
            self.assertFalse(receipt.passed("density", None))


class NewReceipts(unittest.TestCase):
    """What receipt.py accepts from a job collected now, rebuilt from archived reports."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "record"
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.exports = read(FINAL / "record.json")["exports"]

    def shard(self, name, files, status="passed", exports=None, state="done", run=None, commands=()):
        """Lay out a collected job. files maps collected names to archived files or None for empty."""
        shard = Path(tempfile.mkdtemp(dir=self.tmp))
        folder = shard / "files/flow/build/batch" / name
        for target, source in files.items():
            (folder / target).parent.mkdir(parents=True, exist_ok=True)
            (folder / target).write_bytes(gzip.decompress(source.read_bytes()) if source else b"")
        folder.mkdir(parents=True, exist_ok=True)
        exports = exports or {key: self.exports[key] for key in batch.EXPORTS}
        runs = [{"exit": code} for code in commands]
        (folder / "summary.json").write_text(json.dumps({"status": status, "exports": exports, "runs": runs}))
        # The fleet leaves partial out of a final run.json.
        (shard / "status.json").write_text(json.dumps({"state": state}))
        (shard / "run.json").write_text(json.dumps({"exit_code": 0} if run is None else run))
        return shard

    def density(self, low=VERIFIED / "drc/low", high=VERIFIED / "drc/high", **options):
        return self.shard("density", {f"drc/{level}/density.json": folder and folder / "density.json.gz"
                                      for level, folder in (("low", low), ("high", high))}, **options)

    def lvs(self, report, **options):
        return self.shard("lvs", {"extract.json": VERIFIED / "lvs/extract.json.gz", "lvs.json": report}, **options)

    def check(self, name, shard):
        root = Path(tempfile.mkdtemp(dir=self.tmp))
        return receipt.collect(root, [(name, shard)])["checks"][name]

    def test_density_reports_are_complementary_and_from_the_selected_gds(self):
        self.assertEqual(self.check("density", self.density())["refused"], [])
        low, high = VERIFIED / "drc/low", VERIFIED / "drc/high"
        for shard, reasons in (
                (self.density(high=low), ["high: report is for another category list",
                                          "high: report used another control"]),
                (self.density(low=high), ["low: report is for another category list",
                                          "low: report used another control"]),
                (self.density(high=batch.FILLED / "drc/high"), ["high: report read another GDS"])):
            check = self.check("density", shard)
            self.assertEqual((check["passed"], check["refused"]), (False, reasons))

    def test_other_reports_name_their_deck_and_gds(self):
        folder = VERIFIED / "drc"
        for name in ("main", "antenna"):
            good = self.shard(name, {f"drc/{name}.json": folder / f"{name}.json.gz"})
            self.assertTrue(self.check(name, good)["passed"])
        check = self.check("main", self.shard("main", {"drc/main.json": folder / "antenna.json.gz"}))
        self.assertEqual(check["refused"], ["main: report is for another category list"])
        check = self.check("main", self.shard("main", {
            "drc/main.json": VERIFIED / "intermediate/drc/main.json.gz"}))
        self.assertEqual(check["refused"], ["main: report read another GDS"])

    def test_lvs_needs_every_reference_port(self):
        promoted, unpromoted = VERIFIED / "lvs-pins/lvs.json.gz", VERIFIED / "lvs/lvs.json.gz"
        check = self.check("lvs", self.lvs(promoted))
        self.assertEqual((check["passed"], check["result"]["anchored_top_level_pins"]), (True, 92))
        check = self.check("lvs", self.lvs(unpromoted))
        self.assertEqual((check["passed"], check["result"]["reference_only_pin_count"], check["refused"]),
                         (False, 32, ["lvs.py does not accept the comparison"]))
        # The recorded batch verdict predates this condition and stays as written.
        self.assertTrue(read(VERIFIED / "record.json")["checks"]["lvs"]["passed"])

    def test_the_job_must_have_passed_on_these_exports(self):
        promoted = VERIFIED / "lvs-pins/lvs.json.gz"
        self.assertEqual(self.check("lvs", self.lvs(promoted, status="failed"))["refused"], ["job status is failed"])
        other = {key: read(batch.FILLED / "record.json")["exports"][key] for key in batch.EXPORTS}
        self.assertEqual(self.check("density", self.density(exports=other))["refused"],
                         ["job staged other exports than the implementation record"])

    def test_the_fleet_job_must_have_finished(self):
        for state, run in (("failed", {"exit_code": 1}), ("running", {"exit_code": 0, "partial": True}),
                           ("running", {"exit_code": 0}), ("done", {"exit_code": 0, "partial": True}),
                           ("done", {"exit_code": 1}), ("done", {}), (None, {"exit_code": 0})):
            with self.subTest(state=state, run=run):
                check = self.check("density", self.density(state=state, run=run))
                self.assertEqual((check["passed"], len(check["refused"])), (False, 1))
                self.assertIn("fleet job is not a complete success", check["refused"][0])
        # Exit 4 is the accepted result of the klt erc command, not of the job around it.
        report = {"erc.json": VERIFIED / "erc/erc.json.gz"}
        check = self.check("erc", self.shard("erc", report, commands=[batch.ERC_EXIT]))
        self.assertEqual((check["passed"], check["refused"]), (True, []))
        job = self.shard("erc", report, commands=[batch.ERC_EXIT], state="failed", run={"exit_code": batch.ERC_EXIT})
        self.assertFalse(self.check("erc", job)["passed"])

    def antenna(self):
        return self.shard("antenna", {"drc/antenna.json": VERIFIED / "drc/antenna.json.gz"})

    def refuse(self, root, reason):
        """Collecting antenna into root must fail and leave every byte as it was."""
        def contents():
            return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        before = contents()
        with self.assertRaisesRegex(ValueError, reason):
            receipt.collect(root, [("antenna", self.antenna())])
        self.assertEqual(contents(), before)

    def test_changed_evidence_cannot_be_extended(self):
        receipt.collect(self.root, [("density", self.density())])
        report = self.root / "drc/high/density.json.gz"
        kept = report.read_bytes()
        shutil.copyfile(batch.FILLED / "drc/high/density.json.gz", report)
        self.refuse(self.root, "changed or are missing: drc/high/density.json.gz")
        report.unlink()
        self.refuse(self.root, "changed or are missing: drc/high/density.json.gz")
        report.write_bytes(kept)
        self.assertTrue(receipt.collect(self.root, [("antenna", self.antenna())])["checks"]["density"]["passed"])

    def test_only_a_receipt_of_this_implementation_is_extended(self):
        copy = self.tmp / "implementation"
        shutil.copytree(FINAL, copy)
        self.refuse(copy, "not a verification receipt")
        receipt.collect(self.root, [("density", self.density())])
        manifest = self.root / "record.json"
        good = read(manifest)
        for change in ({"implementation_sha256": None}, {"implementation_sha256": "0" * 64}, {"exports": {}}):
            manifest.write_text(json.dumps(dict(good, **change)))
            self.refuse(self.root, "another implementation record")
        manifest.write_text(json.dumps({k: v for k, v in good.items() if k != "implementation_sha256"}))
        self.refuse(self.root, "another implementation record")

    def test_an_extended_record_keeps_its_historical_verdicts(self):
        # The committed receipt as it would be without its antenna job.
        shutil.copytree(VERIFIED, self.root)
        record = read(self.root / "record.json")
        for key in ("jobs", "checks"):
            del record[key]["antenna"]
        for path in [p for p in self.root.rglob("*") if p.is_file()]:
            name = path.relative_to(self.root).as_posix()
            if name.startswith(("drc/antenna", "jobs/antenna")):
                path.unlink()
                del record["artifact_sha256"][name]
        (self.root / "jobs/antenna").rmdir()
        (self.root / "record.json").write_text(json.dumps(record))
        extended = receipt.collect(self.root, [("antenna", self.antenna())])
        self.assertTrue(extended["checks"].pop("antenna")["passed"])
        self.assertEqual((extended["checks"], extended["notes"]), (record["checks"], record["notes"]))
        self.assertEqual(extended["checks"]["lvs"], read(VERIFIED / "record.json")["checks"]["lvs"])

    def test_concurrent_collections_both_stay_in_the_record(self):
        archive, active, overlaps, errors = receipt.archive, [], [], []

        def slow(root, name, shard):
            active.append(name)
            time.sleep(0.5)
            overlaps.append(len(active) > 1)
            job = archive(root, name, shard)
            active.remove(name)
            return job

        def run(name, shard):
            try:
                receipt.collect(self.root, [(name, shard)])
            except Exception as exc:
                errors.append(exc)

        jobs = [("density", self.density()), ("antenna", self.antenna())]
        with mock.patch.object(receipt, "archive", slow):
            threads = [threading.Thread(target=run, args=job) for job in jobs]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual((errors, overlaps), ([], [False, False]))
        record = read(self.root / "record.json")
        self.assertEqual({name: check["passed"] for name, check in record["checks"].items()},
                         {"density": True, "antenna": True})
        files = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(files, set(record["artifact_sha256"]) | {"record.json"})

    def test_a_retry_cannot_reuse_an_archived_report(self):
        receipt.collect(self.root, [("density", self.density())])
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        retry = self.density(high=None, status="failed")
        with self.assertRaisesRegex(ValueError, "density is already archived"):
            receipt.collect(self.root, [("density", retry)])
        # Nor when only the files are left, without the record that names them.
        (self.root / "record.json").rename(self.tmp / "kept.json")
        with self.assertRaisesRegex(ValueError, "density is already archived"):
            receipt.collect(self.root, [("density", retry)])
        shutil.move(self.tmp / "kept.json", self.root / "record.json")
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, before)
        # In a new record the stopped retry is open.
        check = self.check("density", retry)
        self.assertEqual((check["passed"], set(check["result"]["levels"])), (False, {"low"}))
        self.assertIn("high: no report", check["refused"])

    def test_a_later_check_keeps_the_earlier_ones(self):
        receipt.collect(self.root, [("density", self.density())])
        antenna = self.antenna()
        # One refused argument leaves the record as it was.
        with self.assertRaisesRegex(ValueError, "already archived"):
            receipt.collect(self.root, [("antenna", antenna), ("density", self.density())])
        self.assertFalse((self.root / "drc/antenna.json.gz").exists())
        with self.assertRaisesRegex(ValueError, "given twice"):
            receipt.collect(self.root, [("antenna", antenna), ("antenna", antenna)])
        with self.assertRaisesRegex(ValueError, "no shard directory"):
            receipt.collect(self.root, [("antenna", self.tmp / "absent")])
        record = receipt.collect(self.root, [("antenna", antenna)])
        self.assertEqual(record, read(self.root / "record.json"))
        self.assertEqual({name: check["passed"] for name, check in record["checks"].items()},
                         {"density": True, "antenna": True})
        self.assertEqual(set(record["jobs"]), {"density", "antenna"})


def read(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        return json.load(stream)


class Verification(unittest.TestCase):
    """Results recorded for the GDS of the implementation record."""

    def setUp(self):
        self.record = read(VERIFIED / "record.json")
        self.gds = read(FINAL / "record.json")["exports"]["npu_top.gds"]

    def test_artifacts(self):
        parent = FINAL / "record.json"
        self.assertEqual(ROOT / self.record["implementation"], parent)
        self.assertEqual(self.record["implementation_sha256"], digest(parent))
        self.assertEqual(self.record["exports"], read(parent)["exports"])
        stored, raw = self.record["artifact_sha256"], self.record["uncompressed_sha256"]
        self.assertEqual(stored.keys(), {p.relative_to(VERIFIED).as_posix() for p in VERIFIED.rglob("*")
                                         if p.is_file() and p != VERIFIED / "record.json"})
        self.assertEqual(raw.keys(), {name for name in stored if name.endswith(".gz")})
        for name, sha in stored.items():
            with self.subTest(file=name):
                self.assertEqual(digest(VERIFIED / name), sha)
                if name in raw:
                    self.assertEqual(digest(VERIFIED / name, gzip.open), raw[name])

    def test_single_rule_depends_on_record_order(self):
        summary = read(VERIFIED / "m2c1/summary.json")
        self.assertEqual((summary["rule"], summary["deck_sha256"], summary["klayout_native"]),
                         ("M2.c1", m2c1.DECK_SHA256, "KLayout 0.30.12"))
        self.assertEqual(summary["excerpt_sha256"], digest(VERIFIED / "m2c1/m2c1.drc"))
        filled = read(batch.FILLED / "record.json")["exports"]["npu_top.gds"]
        expected = {"pdk_sram": (read(FINAL / "stream.json")["macro_sha256"], None, 0, 0, 4),
                    "filled_sram": (filled, "RM_IHPSG13_2P_1024x32_c2_bm_bist", 2, 0, 4),
                    "filled": (filled, None, 2, 0, 16), "final": (self.gds, None, 0, 0, 16)}
        self.assertEqual(summary["inputs"].keys(), expected.keys())
        for name, (sha, top, deep, flat, cuts) in expected.items():
            with self.subTest(input=name):
                entry = summary["inputs"][name]
                self.assertEqual((entry["gds_sha256"], entry["top"]), (sha, top))
                self.assertEqual((entry["deep"]["markers"], entry["flat"]["markers"]), (deep, flat))
                for mode in ("deep", "flat"):
                    report = VERIFIED / "m2c1" / (entry[mode]["report"] + ".gz")
                    self.assertEqual(digest(report, gzip.open), entry[mode]["report_sha256"])
                    with gzip.open(report) as stream:
                        self.assertEqual(sum(m2c1.markers(stream).values()), entry[mode]["markers"])
                self.assertEqual(set(entry["deep"]["by_cell"]), {m2c1.DECODER} if deep else set())
                # The doubled via cell, and every cut with one short side only.
                measured = entry["measured"]
                self.assertEqual((measured["doubled_at_nm"], measured["copies"]), (["9845,5235"], [2]))
                self.assertEqual(len(measured["vias"]), cuts)
                for via in measured["vias"]:
                    self.assertTrue(via["allowed"])
                    self.assertEqual(sorted(via["enclosure_nm"].values())[:2], [35, 50])
        if m2c1.DECK.exists():
            self.assertEqual(m2c1.rule(), (VERIFIED / "m2c1/m2c1.drc").read_text())

    def test_stream_checks_match_the_filled_layout(self):
        hierarchy = read(VERIFIED / "hierarchy.json")
        self.assertEqual(hierarchy, dict(read(batch.FILLED / "hierarchy.json"), sha256=self.gds))
        report = read(VERIFIED / "pin-audit.json.gz")
        self.assertEqual(report["input_sha256"]["npu_top.gds"], self.gds)
        self.assertEqual(report["input_sha256"]["npu_top.def"], self.record["exports"]["npu_top.def"])

        def audit(data):
            result = data["congestion"]["completeness"]["pin_connectivity"]
            result.pop("elapsed_s")
            for key in ("def_bytes", "gds_bytes"):
                result["workload"].pop(key)
            return result

        found = audit(report)
        self.assertEqual(found, audit(read(batch.FILLED / "pin-audit.json.gz")))
        self.assertEqual((found["status"], found["open_nets"], len(found["unresolved_nets"])),
                         ("unchecked", [], 1439))
        # The terminal check covers the nets the audit skipped, and finds the injected open.
        for name in ("gds-power.json", "open.json"):
            self.assertEqual(read(VERIFIED / name), read(batch.FILLED / name))
        self.assertTrue(read(VERIFIED / "gds-power.json")["passed"])
        self.assertEqual(read(VERIFIED / "open.json")["skipped_signals"]["disconnected"],
                         {"sram_net_24277": ["sram_buf_24277/A"]})

    def test_output_pins_are_compared_by_label(self):
        folder, earlier = VERIFIED / "lvs-pins", batch.RECORDS / "20270101T221140Z"
        inputs = read(folder / "inputs.json")
        archived = read(earlier / "record.json")["uncompressed_sha256"]
        for name in ("extracted.spice", "extract.json", "sram.cdl"):
            self.assertEqual(inputs[name], archived[f"lvs/{name}.gz"])
        for name in ("npu_top.def", "npu_top.v"):
            self.assertEqual(inputs[name], self.record["exports"][name])
        # The batch job extracted the same netlist from the current GDS, and compared it unpromoted.
        self.assertEqual(self.record["uncompressed_sha256"]["lvs/extracted.spice.gz"], inputs["extracted.spice"])
        batched = self.record["checks"]["lvs"]["result"]
        self.assertEqual((batched["status"], batched["power_status"], batched["errors"],
                          batched["anchored_top_level_pins"], batched["reference_only_pin_count"]),
                         ("match", "match", 0, 60, 32))
        self.assertFalse(lvs.accepted(read(VERIFIED / "lvs/lvs.json.gz")))
        self.assertEqual(self.record["jobs"]["lvs"]["exports"]["npu_top.gds"], self.gds)
        report = read(folder / "lvs.json.gz")
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + inputs["layout.spice"])
        self.assertTrue(lvs.accepted(report))
        self.assertFalse(lvs.accepted(read(earlier / "lvs/lvs.json.gz")))
        pins = report["pin_set_difference"]
        self.assertEqual((report["error_count"], report["counts"]["pins"]["reference"],
                          report["top_level_pin_anchoring"]["anchored_pin_count"]), (0, 92, 92))
        self.assertEqual((pins["layout_only_pins"], pins["reference_only_pins"]), (["VDD", "VSS"], []))
        promoted = read(folder / "pins.json")["promoted_from_labels"]
        self.assertEqual({pin["pin"] for pin in promoted}, {f"wb_dat_o[{bit}]" for bit in range(32)})
        for pin in promoted:
            self.assertEqual(pin["label_um"], pin["def_um"])
            self.assertEqual(pin["def_net"].replace("\\", ""), "u_host." + pin["pin"])
        # Exchanging the drivers of two promoted pins must not compare as a match.
        control, swapped = read(folder / "swap/swap.json"), read(folder / "swap/lvs.json.gz")
        self.assertEqual(control["promoted_sha256"], inputs["layout.spice"])
        self.assertEqual(swapped["provenance"]["input"]["content_hash"], "sha256:" + control["control_sha256"])
        self.assertEqual([line["promoted"].split()[1] for line in control["changed_lines"]],
                         ["wb_dat_o[0]", "wb_dat_o[1]"])
        self.assertEqual([line["control"].split()[1] for line in control["changed_lines"]],
                         ["wb_dat_o[1]", "wb_dat_o[0]"])
        self.assertEqual((swapped["status"], swapped["category_error_counts"]), ("mismatch", {"topology": 2}))
        self.assertEqual({item["instance"]["layout"].rsplit("_", 1)[0] for item in swapped["mismatches"]
                          if item["severity"] == "error"}, {"SG13G2_MUX2_2"})
        self.assertFalse(lvs.accepted(swapped))

    @unittest.skipUnless(lvs.LIB.exists(), "needs the pinned PDK")
    def test_promoted_netlist_reproduces(self):
        # From the batch extraction of the current GDS to the netlist that was compared.
        earlier = VERIFIED / "lvs"
        with gzip.open(earlier / "extracted.spice.gz", "rt") as stream:
            original = stream.read()
        with gzip.open(batch.FILLED / "npu_top.def.gz", "rt") as stream:
            declared = lvs.def_pins(stream.read())
        lef = (lvs.LIB / f"lef/{lvs.SRAM}.lef").read_text()
        decl = lvs.header(original, set(lvs.re.findall(r"^\s*PIN\s+(\S+)", lef, lvs.re.M)))
        layout, found = lvs.promote(lvs.HEADER.sub(lambda _: decl, original),
                                    read(earlier / "extract.json.gz"), declared)
        self.assertEqual(hashlib.sha256(layout.encode()).hexdigest(),
                         read(VERIFIED / "lvs-pins/inputs.json")["layout.spice"])
        self.assertEqual({"promoted_from_labels": found}, read(VERIFIED / "lvs-pins/pins.json"))

    def test_supporting_deck_runs_give_no_chip_verdict(self):
        # The four SRAMs alone under the complete maximal deck, in both record orders.
        summary = read(VERIFIED / "sram4/summary.json")
        self.assertEqual(summary["deck_sha256"], m2c1.DECK_SHA256)
        expected = set(read(batch.RECORDS / "20270101T235330Z/drc/maximal.json.gz")["coverage"]["checked"])
        for name, entry in summary["inputs"].items():
            with self.subTest(records=name):
                report = VERIFIED / "sram4" / (entry["report"] + ".gz")
                self.assertEqual(digest(report, gzip.open), entry["report_sha256"])
                with gzip.open(report) as stream:
                    root = ElementTree.parse(stream).getroot()
                self.assertEqual({item.findtext("name") for item in root.find("categories")}, expected)
                self.assertEqual(len(root.find("items")), entry["markers"])
                self.assertEqual((entry["exit"], entry["categories"]), (0, 272))
        self.assertEqual(summary["inputs"]["pdk-records"]["by_rule"], {})
        control = summary["inputs"]["klayout-records"]
        self.assertEqual(control["by_rule"], PROXY_MARKERS)
        self.assertEqual(control["cells"], {"M2.c1": [f"{m2c1.DECODER}:{v}" for v in ("m0", "m90", "r180")]})
        # The main deck on the intermediate GDS, which is not the GDS of this record.
        main = read(VERIFIED / "intermediate/drc/main.json.gz")
        verdict = receipt.deck_verdict(main)
        self.assertEqual((verdict["status"], verdict["violation_count"], verdict["covered"],
                          verdict["categories_checked"]), ("clean", 0, True, 590))
        intermediate = read(FINAL / "patch.json")["gds_sha256"]
        self.assertEqual(verdict["input"], "sha256:" + intermediate)
        self.assertEqual(read(VERIFIED / "intermediate/summary.json")["exports"]["npu_top.gds"], intermediate)
        self.assertNotEqual(intermediate, self.gds)

    def test_results_on_the_current_gds(self):
        checks = self.record["checks"]
        self.assertEqual({name for name, check in checks.items() if check["passed"]}, PASSED)
        self.assertEqual(set(checks) - PASSED, OPEN)
        for name, count in (("main", 590), ("antenna", 31), ("maximal", 272)):
            if name in PASSED:
                self.assertEqual(checks[name]["result"]["categories_checked"], count)
        # The maximal job stopped at its time limit. It has no report, so no verdict.
        stopped = self.record["jobs"]["maximal"]
        self.assertEqual((stopped["state"], stopped["check_status"], checks["maximal"]),
                         ("failed", "failed", {"passed": False, "result": None}))
        self.assertEqual([(run["exit"], run["seconds"] >= 6000) for run in stopped["runs"]], [(1, True)])
        self.assertFalse((VERIFIED / "drc/maximal.json.gz").exists())
        density = checks["density"]["result"]
        self.assertEqual({level: (run["categories_checked"], run["control_markers"])
                          for level, run in density["levels"].items()}, {"low": (29, 88), "high": (23, 106)})
        self.assertEqual(density["categories_checked"], 37)
        erc = checks["erc"]["result"]
        self.assertEqual((erc["status"], erc["findings"], erc["missing_tie_checked"]), ("clean", 0, True))
        self.assertEqual(erc["matched_islands"], dict.fromkeys(batch.ERC_NETS, 1))
        self.assertEqual(len(erc["tie_classes_checked"]), len(batch.ERC_TIES))
        self.assertEqual(erc["inapplicable"], ["erc.supply_short"])
        # Every archived deck database is the one its report hashed, and holds no marker.
        folders = [VERIFIED / "drc" / level for level in checks["density"]["result"]["levels"]]
        reports = [(folder, "density") for folder in folders]
        reports += [(VERIFIED / "drc", name) for name in ("main", "antenna", "maximal") if checks[name]["result"]]
        for folder, name in reports:
            with self.subTest(report=f"{folder.name}/{name}"):
                data = read(folder / f"{name}.json.gz")
                database = folder / name / "report.lyrdb.gz"
                self.assertEqual(data["deck_artifacts"]["files"]["report.lyrdb"]["sha256"],
                                 "sha256:" + digest(database, gzip.open))
                with gzip.open(database) as stream:
                    items = ElementTree.parse(stream).getroot().find("items")
                self.assertEqual(len(items), data["violation_count"])
                self.assertEqual(data["violations"], [] if name in PASSED else data["violations"])

    def test_batch_checks(self):
        klt = read(ROOT / "layout/toolchain.json")["klt_last_verified_commit"]
        pdk = read(ROOT / "flow/pdk/pins.json")["commit"]
        self.assertTrue(set(self.record["jobs"]) <= set(batch.CHECKS))
        for name, job in self.record["jobs"].items():
            with self.subTest(check=name):
                result = receipt.verdict(VERIFIED, name)
                self.assertEqual(self.record["checks"][name],
                                 {"passed": receipt.passed(name, result), "result": result})
                if job["check_status"] is None:
                    # Nothing was collected from this job. The check stays open.
                    self.assertEqual(self.record["checks"][name], {"passed": False, "result": None})
                    continue
                self.assertEqual(job["exports"], {key: self.record["exports"][key] for key in batch.EXPORTS})
                self.assertTrue(job["tools"]["klt"].endswith("+g" + klt[:12]))
                self.assertEqual(job["tools"]["pdk_commit"], pdk)
                self.assertEqual(job["tools"]["klayout_native"], "KLayout 0.30.12")
                if name in batch.DECKS and result:
                    for run in result["levels"].values() if name == "density" else [result]:
                        self.assertEqual(run["input"], "sha256:" + self.gds)


class PortLvs(unittest.TestCase):
    """The batch LVS run that anchors every reference port."""

    def test_record(self):
        record, parent = read(PORTS / "record.json"), FINAL / "record.json"
        self.assertEqual((record["implementation_sha256"], record["exports"]),
                         (digest(parent), read(parent)["exports"]))
        stored = record["artifact_sha256"]
        self.assertEqual(stored.keys(), {p.relative_to(PORTS).as_posix() for p in PORTS.rglob("*")
                                         if p.is_file() and p != PORTS / "record.json"})
        for name, sha in stored.items():
            self.assertEqual(digest(PORTS / name), sha, name)
        self.assertEqual(record["checks"].keys(), {"lvs"})
        self.assertTrue(record["checks"]["lvs"]["passed"])
        self.assertEqual(receipt.refusals(PORTS, "lvs", record["jobs"]["lvs"], record["exports"]), [])
        result = receipt.verdict(PORTS, "lvs")
        self.assertEqual(result, record["checks"]["lvs"]["result"])
        # Checked against the block's port count, not only against the receipt itself.
        self.assertEqual(result["notes"]["topology.top_level_pins_anchored"], 1)
        self.assertEqual((result["anchored_top_level_pins"], result["counts"]["pins"]["reference"]), (92, 92))
        self.assertEqual(digest(PORTS / "lvs/pins.json"), digest(VERIFIED / "lvs-pins/pins.json"))
        self.assertEqual(record["uncompressed_sha256"]["lvs/extracted.spice.gz"],
                         read(VERIFIED / "record.json")["uncompressed_sha256"]["lvs/extracted.spice.gz"])


if __name__ == "__main__":
    unittest.main()
