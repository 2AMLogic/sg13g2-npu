"""Run one four-bank check on a batch instance from the committed exports."""
import argparse
import gzip
import hashlib
import json
import os
import resource
import signal
import subprocess
import sys
import time
from pathlib import Path

from toolchain_pin import BUILD, HERE, PDK, check

ROOT = HERE.parent
ROUTE = BUILD / "par"
RECORDS = ROOT / "flow/par/records"
FILLED = RECORDS / "20270101T191111Z"
IMPLEMENTATION = RECORDS / "20270102T013622Z"
# The NWell strips of well_patch.py change only the GDS. The DEF is the
# filled export. OpenROAD exported the #15 routed Verilog unchanged from
# the filled database.
EXPORTS = {"npu_top.gds": IMPLEMENTATION, "npu_top.def": FILLED,
           "npu_top.v": RECORDS / "20270101T143424Z"}
DECKS = ("main", "antenna", "density", "maximal")
CHECKS = DECKS + ("lvs", "erc")
ERC_NETS = ["VDD", "VDD!", "VDDARRAY!", "VSS", "VSS!"]
ERC_TIES = ['erc.missing_tie:["nwell_tap"]', 'erc.missing_tie:["substrate_tap"]']
# A findings-only run grades no antenna level. Without findings klt
# reports status not_checked and exits 4. Any finding exits 3.
ERC_EXIT = 4


def stage(route=ROUTE):
    """Decompress the recorded exports and refuse any other bytes."""
    expected = json.loads((IMPLEMENTATION / "record.json").read_text())["exports"]
    route.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name, folder in EXPORTS.items():
        digest = hashlib.sha256()
        with gzip.open(folder / f"{name}.gz") as src, (route / name).open("wb") as dst:
            while block := src.read(1 << 20):
                digest.update(block)
                dst.write(block)
        hashes[name] = digest.hexdigest()
        if hashes[name] != expected[name]:
            raise SystemExit(f"{name} is {hashes[name]}, expected {expected[name]}")
    return hashes


def fetch_pdk():
    """Clone the pinned release. toolchain_pin.check() verifies the revision."""
    pin = json.loads((ROOT / "flow/pdk/pins.json").read_text())
    if not PDK.parent.exists():
        subprocess.run(["git", "clone", "--quiet", "--branch", pin["release"], "--depth", "1",
                        f"https://github.com/{pin['repository']}", PDK.parent], check=True)


def commands(name, out, timeout_s):
    gds = ROUTE / "npu_top.gds"
    if name in DECKS:
        return [[sys.executable, HERE / "drc.py", gds, "--deck", name, "--out", out / "drc",
                 "--timeout-s", str(timeout_s)]]
    if name == "lvs":
        return [[sys.executable, HERE / "lvs.py"]]
    return [["klt", "erc", gds, HERE / "erc.json", "--findings-only", "--compact",
             "--progress", "--format", "json", "-o", out / "erc.json"]]


def erc_clean(report):
    """Apply the supply ERC conditions of layout/README.md to a report."""
    coverage = report.get("erc_coverage") or {}
    checked = coverage.get("checked") or []
    islands = {net.get("name"): net.get("matched_islands") for net in report.get("nets") or []}
    return (report.get("erc_status") == "clean" and report.get("erc_findings") == []
            and coverage.get("missing_tie_checked") is True
            and all(name in checked for name in ERC_TIES)
            and all(islands.get(name) == 1 for name in ERC_NETS))


def succeeded(name, out, runs):
    """Decide one check from its exit status and, for ERC, its report."""
    if name != "erc":
        return all(run["exit"] == 0 for run in runs)
    report = out / "erc.json"
    return ([run["exit"] for run in runs] == [ERC_EXIT] and report.exists()
            and erc_clean(json.loads(report.read_text())))


def text(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"unavailable: {exc}"
    return (result.stdout or result.stderr).strip()


def environment():
    memory = next(line.split()[1] for line in Path("/proc/meminfo").read_text().splitlines()
                  if line.startswith("MemTotal"))
    image = Path("/etc/eda-batch-image.json")
    return {
        "klt": text("klt", "--version"),
        "klayout_native": text("klayout", "-v"),
        "klayout_python": text(sys.executable, "-c", "import klayout.db as d; print(d.__version__)"),
        "pdk_commit": text("git", "-C", PDK, "rev-parse", "HEAD"),
        "python": sys.version.split()[0],
        "cpus": os.cpu_count(),
        "memory_kib": int(memory),
        # The job tree has a synthetic HEAD. These identify the submitted source.
        "source_commit": os.environ.get("RS_SOURCE_COMMIT", ""),
        "source_sha256": os.environ.get("RS_SRC_SHA256", ""),
        "image": json.loads(image.read_text()) if image.exists() else None,
    }


def execute(cmd, log, limit):
    """Return the exit status, or "timeout" after killing the whole group."""
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=True)

    def stop(*_):
        os.killpg(proc.pid, signal.SIGKILL)
        raise SystemExit("terminated")

    previous = signal.signal(signal.SIGTERM, stop)
    try:
        return proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        return "timeout"
    finally:
        signal.signal(signal.SIGTERM, previous)


def keep_lvs(out):
    """Keep the reports and the extracted netlist the comparison read."""
    source = BUILD / "lvs"
    for name in ("extract.json", "lvs.json", "sram.cdl", "pins.json"):
        if (source / name).exists():
            (out / name).write_bytes((source / name).read_bytes())
    netlist = source / "extracted.spice"
    if netlist.exists():
        with netlist.open("rb") as src, gzip.GzipFile(out / "extracted.spice.gz", "wb", mtime=0) as dst:
            while block := src.read(1 << 20):
                dst.write(block)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=CHECKS)
    parser.add_argument("--timeout-s", type=int, default=6000,
                        help="wall time limit for the check itself, after setup")
    args = parser.parse_args()
    if args.timeout_s <= 0:
        parser.error("--timeout-s must be positive")
    out = BUILD / "batch" / args.check
    out.mkdir(parents=True)
    os.environ["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    summary = {"check": args.check, "timeout_s": args.timeout_s, "status": "setup", "runs": []}

    def save():
        (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")

    save()
    try:
        fetch_pdk()
        check()
        summary["exports"] = stage()
        summary["environment"] = environment()
        summary["status"] = "running"
        save()
        with (out / "run.log").open("w") as log:
            for cmd in commands(args.check, out, args.timeout_s):
                start = time.monotonic()
                # drc.py stops KLayout itself. Allow it to write the report.
                grace = 600 if args.check in DECKS else 0
                status = execute(cmd, log, args.timeout_s + grace)
                summary["runs"].append({"command": [str(c) for c in cmd], "exit": status,
                                        "seconds": round(time.monotonic() - start, 1)})
        # Largest resident set of any finished descendant, in KiB.
        summary["peak_child_rss_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        passed = succeeded(args.check, out, summary["runs"])
        summary["status"] = "passed" if passed else "failed"
    except SystemExit as exc:
        summary["status"], summary["error"] = "error", str(exc.code)
        raise
    finally:
        if args.check == "lvs":
            keep_lvs(out)
        save()
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
