#!/usr/bin/env python3
"""Check the imported files against upstream.lock.json (offline).

Every file marked ``verbatim`` must hash to the value recorded from the pinned
upstream commit, and the seven PDK-independent RTL files must all be verbatim.
"""

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RTL = {f"rtl/npu_{m}.v" for m in
       ("top", "host", "ctrl", "banks", "array", "pe", "requant")}


def main():
    files = json.loads((REPO / "upstream.lock.json").read_text())["files"]
    bad = []
    for path, entry in files.items():
        if entry["mode"] != "verbatim":
            continue
        got = hashlib.sha256((REPO / path).read_bytes()).hexdigest()
        if got != entry["upstream_sha256"]:
            bad.append(f"{path}: {got} != {entry['upstream_sha256']}")
    bad += [f"{p}: not locked as verbatim" for p in sorted(RTL)
            if files.get(p, {}).get("mode") != "verbatim"]
    for line in bad:
        print(f"FAIL  {line}", file=sys.stderr)
    if not bad:
        n = sum(e["mode"] == "verbatim" for e in files.values())
        print(f"PASS  {n} verbatim files match upstream.lock.json")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
