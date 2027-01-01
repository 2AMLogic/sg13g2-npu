"""Run the pinned IHP SG13G2 KLayout decks and the klt curated subset."""
import argparse
import json
import os
import subprocess
from pathlib import Path

from toolchain_pin import BUILD, PDK, check

# Same main + additional decks as run_drc.py --antenna at the PDK pin.
DECKS = {
    "main": "ihp-sg13g2.drc",
    "antenna": "rule_decks/antenna.drc",
    "density": "rule_decks/density.drc",
    "maximal": "rule_decks/sg13g2_maximal.drc",
    "curated": None,
}


def run(gds, out, name):
    deck = DECKS[name]
    args = ["klt", "drc", gds, "--format", "json", "--portable-paths",
            "--pdk", "ihp-sg13g2", "--pdk-root", PDK.parent]
    env = os.environ.copy()
    env.pop("KLT_DRC_CHECKPOINT", None)
    if deck:
        args += ["--engine", "klayout", "--timeout-s", "3600",
                 "--deck-file", PDK / "libs.tech/klayout/tech/drc" / deck,
                 "--deck-var", f"log={out / (name + '.log')}",
                 "--deck-var", "threads=4", "--deck-var", "run_mode=deep",
                 "--deck-var", "density=true", "--keep-deck-artifacts", out / name,
                 "--omit-deck-output"]
    else:
        # Keep every marker in the per-rule checkpoint, including the
        # large groups in the SRAM. Limit only the JSON summary examples.
        env["KLT_DRC_CHECKPOINT"] = str(out / "curated.ndjson")
        args += ["--deck", "sg13g2", "--max-violations", "100"]
    report = out / f"{name}.json"
    with report.open("x") as fp:
        result = subprocess.run(args, stdout=fp, env=env)
    if not report.stat().st_size:
        raise RuntimeError(f"{name} produced no report (exit {result.returncode})")
    data = json.loads(report.read_text())
    print(name, result.returncode, data.get("status"), data.get("rule_counts"),
          data.get("error", ""), flush=True)
    return (result.returncode == 0 and data.get("status") == "clean"
            and data.get("violation_count") == 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("--out", type=Path, default=BUILD / "drc")
    parser.add_argument("--deck", choices=DECKS)
    args = parser.parse_args()
    check()
    args.out.mkdir(parents=True, exist_ok=True)
    # Collect every deck even when one fails.
    passed = [run(args.gds, args.out.resolve(), name)
              for name in ([args.deck] if args.deck else DECKS)]
    raise SystemExit(0 if all(passed) else 1)
