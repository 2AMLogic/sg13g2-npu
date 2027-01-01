"""Exercise the layout preflight without an EDA install."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import toolchain_pin as pin


class Toolchain(unittest.TestCase):
    def setUp(self):
        info = json.loads((pin.HERE / "toolchain.json").read_text())
        self.version = "klt 0.10.19.dev24+g" + info["klt_last_verified_commit"][:12]
        self.commands = {"place-and-route", "drc", "extract", "lvs", "erc"}
        self.assertEqual(set(info["klt_required_commands"]), self.commands)
        self.commit = json.loads((pin.HERE.parent / "flow/pdk/pins.json").read_text())["commit"]
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.pdk = Path(folder) / "ihp-sg13g2"
        self.pdk.mkdir()
        (self.pdk.parent / ".git").mkdir()
        self.enterContext(patch.object(pin, "PDK", self.pdk))
        self.output = self.enterContext(patch.object(pin, "output"))

    def probe(self, version=None, missing=None, revision=None, dirty=""):
        help_text = "\n".join(f"    {cmd}    description" for cmd in self.commands - {missing})
        self.output.side_effect = [version or self.version, help_text, revision or self.commit, dirty]
        pin.check()

    def test_pinned(self):
        with patch("builtins.print") as show:
            self.probe()
        show.assert_called_once_with(self.version, self.commit, flush=True)

    def test_missing_command(self):
        for command in self.commands:
            with self.subTest(command=command), self.assertRaisesRegex(SystemExit, command):
                self.probe(missing=command)

    def test_missing_klt(self):
        self.output.side_effect = FileNotFoundError("klt")
        with self.assertRaisesRegex(SystemExit, "uv pip install"):
            pin.check()

    def test_wrong_revision(self):
        with self.assertRaisesRegex(SystemExit, "Expected klt"):
            self.probe(version="klt 0.10.19.dev24+g000000000000")
        with self.assertRaisesRegex(SystemExit, "IHP-Open-PDK"):
            self.probe(revision="0" * 40)

    def test_dirty_pdk(self):
        with self.assertRaisesRegex(SystemExit, "changed.lef"):
            self.probe(dirty=" M libs.ref/changed.lef")

    def test_views_only(self):
        (self.pdk.parent / ".git").rmdir()
        with self.assertRaisesRegex(SystemExit, "full PDK"):
            self.probe()
