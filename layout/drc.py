"""Run the pinned IHP SG13G2 KLayout decks and the klt curated subset."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from toolchain_pin import BUILD, HERE, PDK, check

DEFAULT_TIMEOUT_S = 6600

# Same main + additional decks as run_drc.py --antenna at the PDK pin.
DECKS = {
    "main": "ihp-sg13g2.drc",
    "antenna": "rule_decks/antenna.drc",
    "density": "rule_decks/density.drc",
    "maximal": "rule_decks/sg13g2_maximal.drc",
    "curated": None,
}


def density_categories(level):
    """Return the categories the level's control must fire, and all it must report."""
    low = level == "low"
    # From density.drc at the pinned revision. Only the slit checks
    # declare their categories unconditionally, including on clean input.
    expected = ["GFil.g", "LBE.i", "AFil.g3", "AFil.g" if low else "AFil.g1"]
    if low:
        expected.append("AFil.g2")
    metals = [f"M{i}" for i in range(1, 6)]
    for metal in metals:
        expected.extend([metal + (".j" if low else ".k"), metal + "Fil.k"])
        if low:
            expected.append(metal + "Fil.h")
    tops = ["TM1", "TM2"]
    expected.extend(m + (".c" if low else ".d") for m in tops)
    return expected, expected + ["Slt.i_" + m for m in metals + tops]


def density_control(out, level):
    """Exercise conditional density outputs on a separate 2 mm square."""
    from klayout import db

    low = level == "low"
    layout = db.Layout()
    cell = layout.create_cell("control")
    boundary = db.Box(0, 0, 2000000, 2000000)
    cell.shapes(layout.layer(189, 0)).insert(boundary)
    cell.shapes(layout.layer(157, 0)).insert(boundary)
    # Leave GatPoly empty. On the sparse fixture the 820 µm corner
    # fills one 800 µm window completely and leaves others empty.
    for layer in (1, 8, 10, 30, 50, 67, 126, 134):
        shape = db.Box(0, 0, 820000, 820000) if low else boundary
        cell.shapes(layout.layer(layer, 0)).insert(shape)
    path = out / f"{level}.gds"
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(path), options)

    expected, names = density_categories(level)
    manifest = out / f"{level}.txt"
    manifest.write_text("\n".join(sorted(names)) + "\n")
    return ["--negative-control", path, "--negative-control-categories", ",".join(expected),
            "--expect-rule-categories-file", manifest]


def covered(data):
    """Refuse any unmeasured native work, even with an empty marker list."""
    coverage = data.get("coverage", {})
    assertion = data.get("coverage_assertion", {})
    return (assertion.get("satisfied") is True
            and assertion.get("kind") == "expected_rule_category_names"
            and coverage.get("known") is True
            and coverage.get("unknown") == coverage.get("skipped") == []
            and bool(coverage.get("checked"))
            and set(coverage["checked"]) == set(assertion["expected_names"]))


def run(gds, out, name, control=None, *, timeout_s=DEFAULT_TIMEOUT_S):
    deck = DECKS[name]
    args = ["klt", "drc", gds, "--format", "json", "--portable-paths",
            "--pdk", "ihp-sg13g2", "--pdk-root", PDK.parent]
    env = os.environ.copy()
    env.pop("KLT_DRC_CHECKPOINT", None)
    if deck:
        args += ["--engine", "klayout", "--timeout-s", str(timeout_s),
                 "--deck-file", PDK / "libs.tech/klayout/tech/drc" / deck,
                 "--deck-var", f"log={out / (name + '.log')}",
                 "--deck-var", "threads=4", "--deck-var", "run_mode=deep",
                 "--deck-var", "density=true", "--keep-deck-artifacts", out / name,
                 "--omit-deck-output"]
        # Reviewed, independently generated empty-layout inventories. The
        # density deck creates categories conditionally on measured values.
        if control:
            args += density_control(out, control)
        elif name != "density":
            args += ["--expect-rule-categories-file", HERE / f"categories/{name}.txt"]
    else:
        # Keep every marker in the per-rule checkpoint, including the
        # large groups in the SRAM. Limit only the JSON summary examples.
        env["KLT_DRC_CHECKPOINT"] = str(out / "curated.ndjson")
        args += ["--deck", "sg13g2", "--max-violations", "100"]
    report = out / f"{name}.json"
    with report.open("x") as fp:
        result = subprocess.run(args, stdout=fp, env=env, check=False)
    if not report.stat().st_size:
        print(f"{name} produced no report (exit {result.returncode})", file=sys.stderr)
        return False
    data = json.loads(report.read_text())
    print(name, result.returncode, data.get("status"), data.get("rule_counts"),
          data.get("error", ""), flush=True)
    return (result.returncode == 0 and data.get("status") == "clean"
            and data.get("violation_count") == 0 and (not deck or covered(data)))


def verify(gds, out, name, *, timeout_s=DEFAULT_TIMEOUT_S):
    if name != "density":
        return run(gds, out, name, timeout_s=timeout_s)
    # A global minimum and maximum can't both fire on one fixture.
    # Require both complementary checks on the same input.
    for level in ("low", "high"):
        folder = out / level
        folder.mkdir()
        if not run(gds, folder, name, level, timeout_s=timeout_s):
            return False
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("--out", type=Path, default=BUILD / "drc")
    parser.add_argument("--deck", choices=DECKS)
    parser.add_argument("--timeout-s", type=int, default=DEFAULT_TIMEOUT_S,
                        help="wall time limit per native KLayout run, including shutdown")
    args = parser.parse_args()
    if args.timeout_s <= 0:
        parser.error("--timeout-s must be positive")
    check()
    args.out.mkdir(parents=True, exist_ok=True)
    # Collect every deck even when one fails.
    passed = [verify(args.gds, args.out.resolve(), name, timeout_s=args.timeout_s)
              for name in ([args.deck] if args.deck else DECKS)]
    raise SystemExit(0 if all(passed) else 1)
