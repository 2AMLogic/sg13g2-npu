#!/usr/bin/env python3
"""cocotb + Icarus runner. Parameter-driven; nothing here names a DUT.

Defaults run the bit-exact suite against ``npu_top`` at ARRAY_N=8. Every
default can be overridden by an argument or an environment variable, so a
stamped copy needs no edits:

  python verification/runner.py
  python verification/runner.py --param ARRAY_N=4
  python verification/runner.py --toplevel mydut --sources rtl/a.v rtl/b.v \
      --param WIDTH=16 --test-module test_mydut

Each run adds one record under ``verification/records/`` (append-only, see the
README there) and exits non-zero if any test failed, or if ``--require-tests``
was given and the required suite did not run.
"""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import cocotb
from cocotb_tools.runner import get_runner

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

# Test knobs a direct run may set in the environment; they are recorded.
TEST_KNOBS = ("NPU_RANDOM_RUNS", "NPU_CLOCK_PERIOD_NS")


def env(name, default):
    return os.environ.get(name, default)


def _dir(name, default):
    """A directory from the environment; relative values resolve against REPO."""
    return (REPO / env(name, default)).resolve()


# The same file set and seam rule as rtl/sources.sh, which every shell entry
# point reads. This is the one deliberate second implementation of it -- a
# cocotb entry point must not need a shell -- and tests/test_source_list.py
# asserts the two agree, so this is not a claim taken on trust.
RTL_DIR = _dir("NPU_RTL_DIR", "rtl")
PDK_DIR = _dir("NPU_PDK_DIR", "rtl/pdk/sg13g2")
DEFAULT_SOURCES = [
    str(RTL_DIR / f"{f}.v")
    for f in ("npu_top", "npu_host", "npu_ctrl", "npu_banks", "npu_array",
              "npu_pe", "npu_requant")
] + [str(PDK_DIR / "npu_sram_bank.v")]


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    source_override = env("HDL_SOURCES", None)
    p.add_argument(
        "--toplevel",
        default=env("HDL_TOPLEVEL", "npu_top"),
        help="top-level HDL module (env HDL_TOPLEVEL)",
    )
    p.add_argument(
        "--sources",
        nargs="+",
        default=source_override.split() if source_override is not None else DEFAULT_SOURCES.copy(),
        help="HDL source files (env HDL_SOURCES, space-separated)",
    )
    p.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="top-level parameter, repeatable; also exported to the test env "
        "(env HDL_PARAMS, space-separated NAME=VALUE)",
    )
    p.add_argument(
        "--baked-param",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="parameter already elaborated into the sources (a synthesized "
        "netlist has no parameters left): exported to the test env and "
        "recorded, but not passed to iverilog -P; repeatable",
    )
    p.add_argument(
        "--netlist",
        action="store_true",
        default=env("HDL_NETLIST", "") not in ("", "0"),
        help="sources are a synthesized netlist: exported to the test env as "
        "NPU_NETLIST=1 and recorded as netlist_sources, so tests that read "
        "the behavioral hierarchy can skip themselves (env HDL_NETLIST)",
    )
    p.add_argument(
        "--define",
        action="append",
        default=[],
        metavar="NAME[=VALUE]",
        help="preprocessor define passed to iverilog as -DNAME[=VALUE], "
        "repeatable (env HDL_DEFINES, space-separated)",
    )
    p.add_argument(
        "--test-module",
        default=env("TEST_MODULE", "test_bitexact"),
        help="Python test module under --test-dir (env TEST_MODULE)",
    )
    p.add_argument("--test-dir", default=env("TEST_DIR", str(HERE / "tests")))
    p.add_argument("--records-dir", default=env("RECORDS_DIR", str(HERE / "records")))
    p.add_argument("--build-dir", default=env("BUILD_DIR", str(HERE / "sim_build")))
    p.add_argument(
        "--expect-icarus",
        default=env("EXPECT_ICARUS", ""),
        help="fail unless `iverilog -V` mentions this version (env EXPECT_ICARUS)",
    )
    p.add_argument(
        "--testcase",
        default=env("TESTCASE", ""),
        help="run only this test function (env TESTCASE)",
    )
    p.add_argument(
        "--require-tests",
        type=int,
        help="fail unless exactly this many cases execute and every skipped "
        "case is named by --allow-skip",
    )
    p.add_argument(
        "--allow-skip",
        action="append",
        default=[],
        metavar="TEST",
        help="test function that may be skipped under --require-tests, "
        "repeatable (covers all its parametrized cases)",
    )
    p.add_argument(
        "--exact-skips", action="store_true",
        help="require exactly the individual case names supplied to --allow-skip",
    )
    p.add_argument(
        "--seed",
        default=env("NPU_SEED", ""),
        help="random-test seed, exported as NPU_SEED and recorded; drawn "
        "fresh when empty (env NPU_SEED)",
    )
    args = p.parse_args(argv)
    if args.exact_skips and args.require_tests is None:
        p.error("--exact-skips requires --require-tests")
    raw = args.param or (
        [] if args.baked_param else env("HDL_PARAMS", "ARRAY_N=8").split()
    )
    args.params = dict(kv.split("=", 1) for kv in raw)
    args.baked = dict(kv.split("=", 1) for kv in args.baked_param)
    args.defines = args.define or env("HDL_DEFINES", "").split()
    return args


def icarus_version():
    out = subprocess.run(
        ["iverilog", "-V"], capture_output=True, text=True, check=True
    ).stdout
    m = re.search(r"Icarus Verilog version [^\n]*", out)
    return m.group(0) if m else out.splitlines()[0] if out else "unknown"


def read_results(xml_path):
    """Executed and skipped case names and the number of failures.

    A ``--testcase`` filter leaves the unselected tests in the XML as
    ``<testcase>`` elements with a ``<skipped>`` child; they never ran, so
    they are not counted (see verification/records/README.md).
    """
    executed, skipped = [], []
    failures = 0
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        name = case.get("name", "")
        if case.find("skipped") is not None:
            skipped.append(name)
            continue
        executed.append(name)
        if case.find("failure") is not None or case.find("error") is not None:
            failures += 1
    return executed, skipped, failures


def count_results(xml_path):
    """Count executed cases and failures among them."""
    executed, _, failures = read_results(xml_path)
    return len(executed), failures


def suite_problems(xml_path, required, allowed_skips, exact=False):
    """Why the run in ``xml_path`` is not the required suite; empty if it is."""
    problems = []
    executed, skipped, _ = read_results(xml_path)
    if len(executed) != required:
        problems.append(f"{len(executed)} cases executed, {required} required")
    if exact:
        names = executed + skipped
        if "" in names or len(names) != len(set(names)):
            problems.append("missing or duplicate case name")
        if sorted(skipped) != sorted(allowed_skips):
            problems.append(f"expected skips {allowed_skips}, got {skipped}")
    else:
        for name in skipped:
            if not any(name == a or name.startswith(a + "/") for a in allowed_skips):
                problems.append(f"skipped but not allowed: {name}")
    return problems


@contextlib.contextmanager
def locked(build_dir):
    """Hold ``build_dir`` alone: a concurrent run must not rebuild under us."""
    with open(build_dir / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def simulator_env(settings):
    """Keep inherited variables from overriding this run's simulator settings.

    cocotb overlays ``os.environ`` on ``extra_env`` and on its test filter, so
    the simulator could otherwise run a different test, seed or results file
    than the record names. Only cocotb's log settings are passed through.
    """
    saved = dict(os.environ)
    for name in saved:
        if (name in settings
                or name in ("ARRAY_N", "DEPTH_WORDS", "RANDOM_SEED")
                or name.startswith("NPU_")
                or (name.startswith("COCOTB_")
                    and name not in ("COCOTB_LOG_LEVEL", "COCOTB_ANSI_OUTPUT"))):
            del os.environ[name]
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def git(*cmd):
    out = subprocess.run(
        ["git", "-C", str(REPO), *cmd], capture_output=True, text=True
    )
    return out.stdout.strip() if out.returncode == 0 else None


def source_provenance(sources):
    """HEAD, the last commit touching the sources, and whether they are dirty."""
    # Sources outside the repo (a relocated layout) have no history here.
    rel = [r for r in (os.path.relpath(s, REPO) for s in sources)
           if not r.startswith(os.pardir)]
    return {
        "rtl_commit": git("rev-parse", "HEAD"),
        "sources_last_commit": git("log", "-1", "--format=%H", "--", *rel),
        "sources_dirty": bool(git("status", "--porcelain", "--", *rel)),
    }


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_record(records_dir, record):
    now = datetime.now(timezone.utc)
    rid = uuid.uuid4().hex[:8]
    rec_dir = Path(records_dir) / f"{now.strftime('%Y%m%dT%H%M%SZ')}-{rid}"
    rec_dir.mkdir(parents=True, exist_ok=False)
    record = {"id": rid, "utc": now.isoformat(), **record}
    with open(rec_dir / "record.json", "x") as f:  # "x": never overwrite
        json.dump(record, f, indent=2, sort_keys=True)
        f.write("\n")
    return rec_dir


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    version = icarus_version()
    if args.expect_icarus and args.expect_icarus not in version:
        sys.exit(f"Icarus mismatch: want {args.expect_icarus!r}, have {version!r}")

    seed = int(args.seed) if args.seed else random.SystemRandom().getrandbits(32)
    build_dir = Path(args.build_dir).resolve()
    build_dir.mkdir(parents=True, exist_ok=True)
    # Output paths are this invocation's own: cocotb's default results.xml is
    # in test_dir, which every run of the same tests shares.
    run_id = uuid.uuid4().hex
    results_file = build_dir / f"npu_results-{run_id}.json"
    xunit_file = build_dir / f"results-{run_id}.xml"

    knobs = {k: os.environ[k] for k in TEST_KNOBS if k in os.environ}
    sim_settings = {
        **args.params,
        **args.baked,
        **knobs,
        "NPU_SEED": str(seed),
        "NPU_RESULTS_FILE": str(results_file),
        "NPU_NETLIST": "1" if args.netlist else "0",
    }

    runner = get_runner("icarus")
    with locked(build_dir):
        runner.build(
            sources=[Path(s) for s in args.sources],
            hdl_toplevel=args.toplevel,
            parameters=args.params,  # baked params are not -P overrides
            build_dir=build_dir,
            build_args=["-g2012", *(f"-D{d}" for d in args.defines)],
            timescale=("1ns", "1ps"),
            always=True,
        )
        with simulator_env(sim_settings):
            runner.test(
                hdl_toplevel=args.toplevel,
                test_module=args.test_module,
                test_dir=args.test_dir,
                build_dir=build_dir,
                results_xml=str(xunit_file),
                test_filter=args.testcase or None,
                extra_env=sim_settings,
            )
    executed, skipped, failures = read_results(xunit_file)
    tests = len(executed)
    passed = tests > 0 and failures == 0
    suite = {}
    if args.require_tests is not None:
        problems = suite_problems(xunit_file, args.require_tests, args.allow_skip, args.exact_skips)
        for problem in problems:
            print(f"incomplete suite: {problem}", file=sys.stderr)
        passed = passed and not problems
        suite = {
            "required_tests": args.require_tests,
            "exact_skips": args.exact_skips,
            "allowed_skips": args.allow_skip,
            "suite_problems": problems,
        }
    results = json.loads(results_file.read_text()) if results_file.exists() else {}
    results_file.unlink(missing_ok=True)
    xunit_file.unlink()
    rec_dir = write_record(
        args.records_dir,
        {
            "toplevel": args.toplevel,
            "sources": [os.path.relpath(s, HERE.parent) for s in args.sources],
            "source_sha256": {
                os.path.relpath(s, HERE.parent): sha256_file(s) for s in args.sources
            },
            "defines": args.defines,
            "parameters": {**args.params, **args.baked},
            "baked_parameters": sorted(args.baked),
            "netlist_sources": args.netlist,
            "test_module": args.test_module,
            "cocotb": cocotb.__version__,
            "simulator": version,
            "passed": passed,
            "tests": tests,
            "executed": executed,
            "skipped": skipped,
            "failures": failures,
            "seed": seed,
            "test_knobs": knobs,
            "testcase": args.testcase or None,
            **suite,
            "results": results,
            **source_provenance(args.sources),
        },
    )
    print(f"record: {rec_dir}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
