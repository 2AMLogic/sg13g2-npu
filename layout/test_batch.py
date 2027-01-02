"""Check batch job staging and commands without running a full-chip check."""
import gzip
import hashlib
import json
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import batch


class Staging(unittest.TestCase):
    def fixture(self, tmp, recorded):
        record = Path(tmp) / "record"
        record.mkdir()
        for name in batch.EXPORTS:
            with gzip.open(record / f"{name}.gz", "wb") as fp:
                fp.write(name.encode())
        exports = {name: hashlib.sha256(recorded(name)).hexdigest() for name in batch.EXPORTS}
        (record / "record.json").write_text(json.dumps({"exports": exports}))
        return record

    def test_recorded_bytes_only(self):
        for recorded, accepted in ((str.encode, True), (lambda name: b"other", False)):
            with tempfile.TemporaryDirectory() as tmp:
                record = self.fixture(tmp, recorded)
                route = Path(tmp) / "par"
                with patch.object(batch, "IMPLEMENTATION", record), \
                        patch.object(batch, "EXPORTS", dict.fromkeys(batch.EXPORTS, record)):
                    if accepted:
                        hashes = batch.stage(route)
                        self.assertEqual(set(hashes), set(batch.EXPORTS))
                        self.assertEqual((route / "npu_top.v").read_bytes(), b"npu_top.v")
                    else:
                        with self.assertRaises(SystemExit):
                            batch.stage(route)

    def test_committed_exports_are_the_patched_layout(self):
        record = json.loads((batch.IMPLEMENTATION / "record.json").read_text())
        self.assertEqual(set(batch.EXPORTS) - set(record["exports"]), set())
        for name, folder in batch.EXPORTS.items():
            self.assertTrue((folder / f"{name}.gz").is_file(), name)
        # Only the GDS differs from the filled layout, which reuses the #15 Verilog.
        filled = json.loads((batch.FILLED / "record.json").read_text())["exports"]
        self.assertEqual({name for name in filled if filled[name] != record["exports"][name]},
                         {"npu_top.gds"})
        self.assertEqual(batch.EXPORTS["npu_top.gds"], batch.IMPLEMENTATION)
        self.assertEqual(batch.EXPORTS["npu_top.def"], batch.FILLED)
        route = json.loads((batch.EXPORTS["npu_top.v"] / "record.json").read_text())
        self.assertIn(record["exports"]["npu_top.v"], json.dumps(route))


class Commands(unittest.TestCase):
    def test_requirements_follow_the_toolchain_pin(self):
        pin = json.loads((batch.HERE / "toolchain.json").read_text())
        lines = (batch.HERE / "batch-requirements.txt").read_text().splitlines()
        self.assertIn(pin["klt_install"], lines)

    def test_every_check_reads_the_staged_layout(self):
        out = Path("out")
        for name in batch.CHECKS:
            (cmd,) = batch.commands(name, out, 90)
            if name in batch.DECKS:
                self.assertEqual(cmd[1:], [batch.HERE / "drc.py", batch.ROUTE / "npu_top.gds",
                                           "--deck", name, "--out", out / "drc",
                                           "--timeout-s", "90"])
            elif name == "lvs":
                self.assertEqual(cmd[1:], [batch.HERE / "lvs.py"])
            else:
                self.assertEqual(cmd[:4], ["klt", "erc", batch.ROUTE / "npu_top.gds",
                                           batch.HERE / "erc.json"])
                self.assertIn("--findings-only", cmd)

    def test_erc_is_decided_by_the_report(self):
        report = {"erc_status": "clean", "erc_findings": [],
                  "erc_coverage": {"missing_tie_checked": True, "checked": list(batch.ERC_TIES)},
                  "nets": [{"name": name, "matched_islands": 1} for name in batch.ERC_NETS]}
        self.assertTrue(batch.erc_clean(report))
        changes = [{"erc_status": "violations"}, {"erc_findings": [{"rule": "erc.missing_tie"}]},
                   {"erc_coverage": {"missing_tie_checked": False, "checked": list(batch.ERC_TIES)}},
                   {"erc_coverage": {"missing_tie_checked": True, "checked": batch.ERC_TIES[:1]}},
                   {"nets": report["nets"][1:]},
                   {"nets": [dict(report["nets"][0], matched_islands=2)] + report["nets"][1:]}]
        for change in changes:
            self.assertFalse(batch.erc_clean(dict(report, **change)), change)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            # A findings-only run without findings exits 4. Require the report too.
            self.assertFalse(batch.succeeded("erc", out, [{"exit": 4}]))
            (out / "erc.json").write_text(json.dumps(report))
            self.assertTrue(batch.succeeded("erc", out, [{"exit": 4}]))
            for status in (0, 3, "timeout"):
                self.assertFalse(batch.succeeded("erc", out, [{"exit": status}]))
            (out / "erc.json").write_text(json.dumps(dict(report, erc_status="violations")))
            self.assertFalse(batch.succeeded("erc", out, [{"exit": 4}]))
            self.assertTrue(batch.succeeded("lvs", out, [{"exit": 0}]))
            self.assertFalse(batch.succeeded("lvs", out, [{"exit": 4}]))

    def test_timeout_stops_the_whole_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "late"
            child = f"import time; time.sleep(3); open({str(marker)!r}, 'w')"
            parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
            handler = signal.getsignal(signal.SIGTERM)
            with (Path(tmp) / "log").open("w") as log:
                self.assertEqual(batch.execute([sys.executable, "-c", parent], log, 0.5), "timeout")
                self.assertEqual(batch.execute([sys.executable, "-c", "raise SystemExit(3)"], log, 30), 3)
            self.assertIs(signal.getsignal(signal.SIGTERM), handler)
            import time
            time.sleep(3.5)
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
