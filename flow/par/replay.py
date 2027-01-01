"""Replay the pre-fix floorplan without consuming the full route's output path."""
import gzip
import hashlib
import json
import subprocess
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / "build"
OLD = HERE / "records/20270101T0249Z"
MASTER = "RM_IHPSG13_2P_1024x32_c2_bm_bist"


def hierarchy(gds, source):
    layout, library = db.Layout(), db.Layout()
    layout.read(str(gds))
    library.read(str(source))
    top = layout.top_cell()
    if top.name != "npu_top":
        raise ValueError(f"unexpected top {top.name}")
    instances = [str(i.trans) for i in top.each_inst() if i.cell.name == MASTER]
    if len(instances) != 4:
        raise ValueError(f"expected four SRAMs, got {instances}")

    def descendants(cell):
        return {cell.layout().cell(i).name for i in cell.called_cells()}

    children = descendants(library.cell(MASTER))
    if not children or descendants(layout.cell(MASTER)) != children:
        raise ValueError("merged SRAM hierarchy differs from the pinned library")
    leaves = sorted(c for c in children if library.cell(c).is_empty())
    return {"instances": sorted(instances), "descendants": len(children), "empty_leaves": leaves}


def main():
    request = json.loads((HERE / "place-and-route.json").read_text())
    request["outputs"]["dir"] = "replay"
    scratch = BUILD / "replay-request.json"
    scratch.write_text(json.dumps(request))
    raw = gzip.decompress((OLD / "npu_top.floorplan.def.gz").read_bytes())
    digest = hashlib.sha256(raw).hexdigest()
    if digest != json.loads((OLD / "record.json").read_text())["floorplan_def_sha256"]:
        raise ValueError("checkpoint DEF hash mismatch")
    (BUILD / "replay.def").write_bytes(raw)
    result = subprocess.check_output([
        "klt", "place-and-route", scratch, "--from-def", BUILD / "replay.def",
        "--pdk", "ihp-sg13g2", "--pdk-root", BUILD / "pdk", "--format", "json",
    ])
    report = json.loads(result)
    if (report["status"] != "ok" or report["stage_reached"] != "merge"
            or report["from_def"]["def_content_hash"] != "sha256:" + digest):
        raise ValueError("merge failed or used the wrong DEF")
    (BUILD / "replay.json").write_bytes(result)
    info = hierarchy(BUILD / "replay/npu_top_from_def.gds", HERE / request["macros"][0]["gds"])
    (BUILD / "hierarchy.json").write_text(json.dumps(info, indent=2) + "\n")
    print(info)


if __name__ == "__main__":
    main()
