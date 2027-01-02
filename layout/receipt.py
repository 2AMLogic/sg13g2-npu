"""Archive collected batch results for the implementation under test as one record."""
import argparse
import contextlib
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path

import batch
import drc
import lvs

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
    """Grade a recorded result alone. New receipts must also meet refusals()."""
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


def deck_refusals(data, expected, label):
    if set((data.get("coverage_assertion") or {}).get("expected_names") or []) != set(expected):
        return [f"{label}: report is for another category list"]
    return []


def refusals(root, name, job, exports):
    """Say why a new receipt can't pass, from the job and its archived reports.

    The recorded result omits some of what identifies a report, and records
    written before these conditions keep the verdict they were given.
    """
    found = []
    # batch.py exits 0 when it accepts a check, also for ERC, where klt itself exits 4.
    if (job["state"], job["partial"], job["exit_code"]) != ("done", False, 0):
        found.append(f"fleet job is not a complete success: state {job['state']}, "
                     f"partial {job['partial']}, exit code {job['exit_code']}")
    if job["check_status"] != "passed":
        found.append(f"job status is {job['check_status']}")
    if job["exports"] != {key: exports[key] for key in batch.EXPORTS}:
        found.append("job staged other exports than the implementation record")
    if not passed(name, verdict(root, name)):
        found.append("archived report is missing or does not pass")
    # Every report that names the GDS it read.
    if name == "density":
        paths = {level: root / f"drc/{level}/density.json.gz" for level in LEVELS}
    else:
        paths = {name: root / {"lvs": "lvs/extract.json.gz", "erc": "erc/erc.json.gz"}.get(
            name, f"drc/{name}.json.gz")}
    for label, path in paths.items():
        if not path.exists():
            found.append(f"{label}: no report")
            continue
        data = load(path)
        source = ((data.get("provenance") or {}).get("input") or {}).get("content_hash")
        if source != "sha256:" + exports["npu_top.gds"]:
            found.append(f"{label}: report read another GDS")
        if name == "density":
            fired, names = drc.density_categories(label)
            found += deck_refusals(data, names, label)
            if set((data.get("negative_control") or {}).get("expected_categories") or []) != set(fired):
                found.append(f"{label}: report used another control")
        elif name in batch.DECKS:
            names = (drc.HERE / f"categories/{name}.txt").read_text().split()
            found += deck_refusals(data, names, label)
    if name == "lvs" and (root / "lvs/lvs.json.gz").exists() and not lvs.accepted(load(root / "lvs/lvs.json.gz")):
        found.append("lvs.py does not accept the comparison")
    return found


def archived(root, name):
    """List what an earlier collection of this check left in the record."""
    kind = name if name in KEEP else "deck"
    targets = [target.format(n=name) for target in KEEP[kind].values()]
    return [target for target in targets + [f"jobs/{name}"] if (root / target).exists()]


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


@contextlib.contextmanager
def exclusive(root):
    """Wait for any other collection on this host. The lock is on the parent, so it leaves no file."""
    root.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(root.parent, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def resume(root, record):
    """Return the receipt to extend. Refuse other records and changed evidence."""
    earlier = json.loads((root / "record.json").read_text())
    if not isinstance(earlier, dict) or not all(
            isinstance(earlier.get(key), dict) for key in ("jobs", "checks", "artifact_sha256")):
        raise ValueError(f"{root} holds a record that is not a verification receipt")
    if any(earlier.get(key) != record[key] for key in ("implementation", "implementation_sha256", "exports")):
        raise ValueError(f"{root} belongs to another implementation record")
    changed = [name for name, expected in earlier["artifact_sha256"].items()
               if not (root / name).is_file() or digest(root / name) != expected]
    if changed:
        raise ValueError(f"{root}: recorded files changed or are missing: {', '.join(changed)}")
    return earlier


def collect(root, shards):
    """Add each (check, shard) to the record. An archived check is never replaced."""
    root = root.resolve()
    with exclusive(root):
        return extend(root, shards)


def extend(root, shards):
    parent = batch.IMPLEMENTATION / "record.json"
    record = {"implementation": parent.relative_to(ROOT).as_posix(),
              "implementation_sha256": digest(parent),
              "exports": json.loads(parent.read_text())["exports"], "jobs": {}, "checks": {}}
    if (root / "record.json").exists():
        record = resume(root, record)
    # Validate every argument before writing anything.
    names = [name for name, _ in shards]
    for name, shard in shards:
        if name not in batch.CHECKS:
            raise ValueError(f"unknown check {name}")
        if names.count(name) > 1:
            raise ValueError(f"{name} is given twice")
        if not shard.is_dir():
            raise ValueError(f"{name}: no shard directory {shard}")
        if name in record["jobs"] or name in record["checks"] or archived(root, name):
            raise ValueError(f"{name} is already archived in {root}. Collect a retry into a new record")
    for name, shard in shards:
        job = record["jobs"][name] = archive(root, name, shard)
        refused = refusals(root, name, job, record["exports"])
        record["checks"][name] = {"passed": not refused, "result": verdict(root, name), "refused": refused}
    manifest, draft = root / "record.json", root / "record.json.tmp"
    stored = sorted(p for p in root.rglob("*") if p.is_file() and p not in (manifest, draft))
    record["artifact_sha256"] = {p.relative_to(root).as_posix(): digest(p) for p in stored}
    record["uncompressed_sha256"] = {p.relative_to(root).as_posix(): digest(p, gzip.open)
                                     for p in stored if p.suffix == ".gz"}
    root.mkdir(parents=True, exist_ok=True)
    # A reader or an interrupted run sees the old manifest or the new one, never a part.
    draft.write_text(json.dumps(record, indent=2) + "\n")
    draft.replace(manifest)
    for name, check in record["checks"].items():
        print(name, "passed" if check["passed"] else "open", "; ".join(check.get("refused", [])),
              json.dumps(check["result"])[:300])
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("shards", nargs="+", metavar="CHECK=SHARD_DIR")
    args = parser.parse_args()
    shards = [(name, Path(shard)) for name, _, shard in (item.partition("=") for item in args.shards)]
    try:
        collect(args.record, shards)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
