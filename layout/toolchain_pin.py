"""Check the physical verification tool and the full PDK checkout."""
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / "flow/build"
PDK = BUILD / "pdk/ihp-sg13g2"


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.PIPE).strip()


def check():
    pin = json.loads((HERE / "toolchain.json").read_text())
    commit = pin["klt_last_verified_commit"]
    if not pin["klt_install"].endswith("@" + commit):
        raise SystemExit("klt_install and klt_last_verified_commit disagree in layout/toolchain.json")
    install = f"Install with uv pip install {pin['klt_install']}"
    try:
        version = output("klt", "--version")
        commands = set(re.findall(r"^    ([\w-]+)\s", output("klt", "--help"), re.MULTILINE))
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Cannot run klt: {exc}. {install}") from None
    missing = set(pin["klt_required_commands"]) - commands
    # This build reports the first 12 digits of the revision in its local version.
    if missing or not version.endswith("+g" + commit[:12]):
        raise SystemExit(f"Expected klt {commit}, got {version}. "
                         f"Missing commands: {sorted(missing)}. {install}")
    pdk_pin = json.loads((HERE.parent / "flow/pdk/pins.json").read_text())
    expected = f"Expected clean IHP-Open-PDK {pdk_pin['commit']} under {PDK.parent}"
    if not (PDK.parent / ".git").exists() or not PDK.is_dir():
        raise SystemExit(f"{expected}. Clone the full PDK before running layout checks.")
    try:
        revision = output("git", "-C", PDK, "rev-parse", "HEAD")
        dirty = output("git", "-C", PDK, "status", "--porcelain", "--", "libs.ref",
                       "libs.tech/klayout", "libs.tech/librelane/openrcx")
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"{expected}. Cannot check PDK with git: {exc}") from None
    if revision != pdk_pin["commit"] or dirty:
        raise SystemExit(f"{expected}, got {revision}\n{dirty}")
    print(version, pdk_pin["commit"], flush=True)


if __name__ == "__main__":
    check()
