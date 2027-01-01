"""Check the physical verification tool and the full PDK checkout."""
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / "flow/build"
PDK = BUILD / "pdk/ihp-sg13g2"


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def check():
    pin = json.loads((HERE / "toolchain.json").read_text())
    commands = set(re.findall(r"^    ([\w-]+)\s", output("klt", "--help"), re.M))
    missing = set(pin["klt_required_commands"]) - commands
    version = output("klt", "--version")
    if missing or "+g" + pin["klt_last_verified_commit"][:12] not in version:
        raise SystemExit(f"{version}, missing {sorted(missing)}. Install with "
                         f"uv pip install {pin['klt_install']}")
    pdk_pin = json.loads((HERE.parent / "flow/pdk/pins.json").read_text())
    if (output("git", "-C", PDK, "rev-parse", "HEAD") != pdk_pin["commit"]
            or output("git", "-C", PDK, "status", "--porcelain", "--", "libs.ref",
                      "libs.tech/klayout", "libs.tech/librelane/openrcx")):
        raise SystemExit(f"Expected clean IHP-Open-PDK {pdk_pin['commit']} under {PDK.parent}")
    print(version, pdk_pin["commit"], flush=True)


if __name__ == "__main__":
    check()
