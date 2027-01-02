"""Archive collected batch results for the filled layout as one record."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import batch
import drc

ROOT = batch.ROOT
# Collected name -> archived name, relative to the check's batch directory.
KEEP = {
    "deck": {"drc/{n}.json": "drc/{n}.json.gz", "drc/{n}.log": "drc/{n}.log.gz",
             "drc/{n}/report.lyrdb": "drc/{n}/report.lyrdb.gz",
             "drc/{n}/deck-stdout.log": "drc/{n}/deck-stdout.log.gz"},
    "lvs": {"extract.json": "lvs/extract.json.gz", "lvs.json": "lvs/lvs.json.gz",
            "sram.cdl": "lvs/sram.cdl.gz", "extracted.spice.gz": "lvs/extracted.spice.gz",
            "pins.json": "lvs/pins.json"},
    "erc": {"erc.json": "erc/erc.json.gz"},
}
# The density deck runs once against each control fixture, in its own folder.
LEVELS = ("low", "high")
KEEP["density"] = {f"drc/{level}/density{tail}": f"drc/{level}/density{tail}.gz" for level in LEVELS
                   for tail in (".json", ".log", "/report.lyrdb", "/deck-stdout.log")}


def digest(path, opener=open):
    with opener(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def store(data, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix == ".gz":
        with target.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as stream:
            stream.write(data)
    else:
        target.write_bytes(data)


def load(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        return json.load(stream)


def deck_verdict(data):
    coverage = data.get("coverage", {})
    return {"status": data.get("status"), "violation_count": data.get("violation_count"),
            "rule_counts": data.get("rule_counts"), "covered": drc.covered(data),
            "categories_checked": len(coverage.get("checked") or []),
            "input": data.get("provenance", {}).get("input", {}).get("content_hash")}


def density_verdict(root):
    """Both complementary runs, or whichever of them left a report."""
    levels, checked = {}, set()
    for level in LEVELS:
        path = root / f"drc/{level}/density.json.gz"
        if path.exists():
            data = load(path)
            control = data.get("negative_control") or {}
            levels[level] = dict(deck_verdict(data), control_status=control.get("status"),
                                 control_markers=control.get("violation_count"))
            checked.update(data.get("coverage", {}).get("checked") or [])
    return {"levels": levels, "categories_checked": len(checked)} if levels else None


def lvs_verdict(data):
    power = data.get("power_connectivity") or {}
    pins = data.get("pin_set_difference") or {}
    return {"status": data.get("status"), "power_status": power.get("status"),
            "unchecked_expected_pins": power.get("unchecked_expected_pins"),
            "excluded_pins": power.get("excluded_pins"),
            "power_findings": power.get("finding_count"),
            "instances": power.get("instance_count"), "counts": data.get("counts"),
            "errors": data.get("error_count"),
            # Warnings the comparison applied before matching. They are not errors.
            "notes": data.get("category_counts"),
            "anchored_top_level_pins": (data.get("top_level_pin_anchoring") or {}).get("anchored_pin_count"),
            "layout_only_pins": pins.get("layout_only_pins"),
            "reference_only_pin_count": pins.get("reference_only_pins_count"),
            "body_verification": (data.get("body_verification") or {}).get("status"),
            "error": data.get("error")}


def erc_verdict(data):
    coverage = data.get("erc_coverage") or {}
    islands = {net.get("name"): net.get("matched_islands") for net in data.get("nets") or []}
    return {"status": data.get("erc_status"), "findings": len(data.get("erc_findings") or []),
            "accepted": batch.erc_clean(data),
            "missing_tie_checked": coverage.get("missing_tie_checked"),
            "tie_classes_checked": [name for name in batch.ERC_TIES
                                    if name in (coverage.get("checked") or [])],
            "tie_classes_by_well_assertion": coverage.get("checked_by_well_assertion"),
            "inapplicable": [item.get("id") for item in coverage.get("inapplicable") or []],
            "matched_islands": {name: islands.get(name) for name in batch.ERC_NETS},
            "antenna_status": data.get("status"), "error": data.get("error")}


def verdict(root, name):
    """Recompute one check's result from the archived report, if it exists."""
    if name == "density":
        return density_verdict(root)
    if name in batch.DECKS:
        path, reader = root / f"drc/{name}.json.gz", deck_verdict
    elif name == "lvs":
        path, reader = root / "lvs/lvs.json.gz", lvs_verdict
    else:
        path, reader = root / "erc/erc.json.gz", erc_verdict
    return reader(load(path)) if path.exists() else None


def passed(name, result):
    if not result:
        return False
    if name == "density":
        levels = result["levels"]
        return set(levels) == set(LEVELS) and all(
            passed("main", level) and level["control_status"] == "passed" and level["control_markers"] > 0
            for level in levels.values())
    if name in batch.DECKS:
        return (result["status"], result["violation_count"], result["covered"]) == ("clean", 0, True)
    if name == "lvs":
        return (result["status"] == result["power_status"] == "match" and result["errors"] == 0
                and result["unchecked_expected_pins"] == result["excluded_pins"] == [])
    return result["accepted"] is True


def archive(root, name, shard):
    """Copy one collected shard. Return its fleet and in-job summaries."""
    files = shard / "files/flow/build/batch" / name
    kind = name if name in KEEP else "deck"
    for source, target in KEEP[kind].items():
        path = files / source.format(n=name)
        # A run that was stopped leaves empty files. They are not reports.
        if path.exists() and path.stat().st_size:
            data = path.read_bytes()
            if path.suffix == ".gz":
                data = gzip.decompress(data)
            store(data, root / target.format(n=name))
    summary = json.loads((files / "summary.json").read_text()) if (files / "summary.json").exists() else {}
    environment = summary.get("environment") or {}
    if environment.get("image"):
        # Keep the baked tool and PDK versions. Drop host provisioning detail.
        environment["image"] = {key: environment["image"].get(key)
                                for key in ("profile", "built_at", "pin_digest", "tools", "pdk")}
    if summary:
        store(json.dumps(summary, indent=2).encode() + b"\n", root / f"jobs/{name}/summary.json")
    if (files / "run.log").exists():
        store((files / "run.log").read_bytes(), root / f"jobs/{name}/run.log.gz")
    # The fleet's own receipts stay with the fleet. Record what identifies the run.
    run, status = ({} if not (shard / part).exists() else json.loads((shard / part).read_text())
                   for part in ("run.json", "status.json"))
    return {"job": status.get("job_id"), "state": status.get("state"),
            "partial": run.get("partial", False), "exit_code": run.get("exit_code"),
            "wall_seconds": run.get("wall_seconds"), "instance_type": run.get("instance_type"),
            "image_id": run.get("image_id"), "source_commit": run.get("commit"),
            "source_tarball_sha256": run.get("input_sha256", {}).get("source_tarball"),
            "check_status": summary.get("status"), "runs": summary.get("runs"),
            "peak_child_rss_kib": summary.get("peak_child_rss_kib"),
            "exports": summary.get("exports"),
            "tools": {key: (summary.get("environment") or {}).get(key)
                      for key in ("klt", "klayout_native", "klayout_python", "pdk_commit", "cpus",
                                  "memory_kib")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("shards", nargs="+", metavar="CHECK=SHARD_DIR")
    args = parser.parse_args()
    root = args.record
    parent = batch.IMPLEMENTATION / "record.json"
    record = {"implementation": parent.relative_to(ROOT).as_posix(),
              "implementation_sha256": digest(parent),
              "exports": json.loads(parent.read_text())["exports"], "jobs": {}, "checks": {}}
    if (root / "record.json").exists():
        record["notes"] = json.loads((root / "record.json").read_text()).get("notes", {})
    for item in args.shards:
        name, _, shard = item.partition("=")
        if name not in batch.CHECKS:
            parser.error(f"unknown check {name}")
        record["jobs"][name] = archive(root, name, Path(shard))
        result = verdict(root, name)
        record["checks"][name] = {"passed": passed(name, result), "result": result}
    stored = sorted(p for p in root.rglob("*") if p.is_file() and p != root / "record.json")
    record["artifact_sha256"] = {p.relative_to(root).as_posix(): digest(p) for p in stored}
    record["uncompressed_sha256"] = {p.relative_to(root).as_posix(): digest(p, gzip.open)
                                     for p in stored if p.suffix == ".gz"}
    (root / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    for name, check in record["checks"].items():
        print(name, "passed" if check["passed"] else "open", json.dumps(check["result"])[:300])


if __name__ == "__main__":
    main()
