#!/usr/bin/env python3
"""Fetch the pinned IHP SG13G2 views listed in pins.json, verifying sha256.

  python3 flow/pdk/fetch.py            # into flow/build/pdk (or $NPU_SG13G2_PDK)

A file already present with the right hash is kept. A hash mismatch is fatal.
"""

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def root():
    return (REPO / os.environ.get("NPU_SG13G2_PDK", "flow/build/pdk")).resolve()


def pins():
    return json.loads((HERE / "pins.json").read_text())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    p = pins()
    base = f"https://raw.githubusercontent.com/{p['repository']}/{p['commit']}/"
    for path, want in p["files"].items():
        dest = root() / path
        if dest.is_file() and digest(dest.read_bytes()) == want:
            continue
        with urllib.request.urlopen(base + path, timeout=120) as r:
            data = r.read()
        if digest(data) != want:
            sys.exit(f"sha256 mismatch for {path}: got {digest(data)}, want {want}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"fetched {path}")
    print(f"PDK views at {root()} ({p['commit']})")


if __name__ == "__main__":
    main()
