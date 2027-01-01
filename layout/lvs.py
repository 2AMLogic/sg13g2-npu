"""Check the as-built gate-level reference and both power domains."""
import argparse
import json
import re
import subprocess

from toolchain_pin import BUILD, HERE, PDK, check

ROUTE = BUILD / "par"
OUT = BUILD / "lvs"
SRAM = "RM_IHPSG13_2P_1024x32_c2_bm_bist"
LIB = PDK / "libs.ref/sg13g2_sram"
HEADER = re.compile(rf"^\.subckt\s+{SRAM}\s.*(?:\n\+.*)*", re.M | re.I)


def header(text, pins):
    """Only change <bit> to [bit] in the SRAM formal pin list, in place."""
    match, = HEADER.finditer(text)
    normalized = re.sub(r"<(\d+)>", r"[\1]", match.group())
    actual = normalized.replace("\n+", " ").split()[2:]
    if len(actual) != len(pins) or set(actual) != pins:
        raise ValueError(f"{SRAM} terminal mismatch against LEF: {set(actual) ^ pins}")
    return normalized


def compare():
    # The macro GDS and CDL use A_ADDR<9>, whereas klt's Verilog bus
    # binding and the LEF use A_ADDR[9]. Neither side reorders terminals.
    lef = (LIB / f"lef/{SRAM}.lef").read_text()
    pins = set(re.findall(r"^\s*PIN\s+(\S+)", lef, re.M))
    cdl = (LIB / f"cdl/{SRAM}.cdl").read_text()
    (OUT / "sram.cdl").write_text(header(cdl, pins) + "\n.ENDS\n")
    original = (OUT / "extracted.spice").read_text()
    decl = header(original, pins)
    (OUT / "layout.spice").write_text(HEADER.sub(lambda _: decl, original))
    result = OUT / "lvs.json"
    with result.open("x") as fp:
        proc = subprocess.run(["klt", "lvs", HERE / "lvs.json", "--format", "json"], cwd=HERE, stdout=fp)
    report = json.loads(result.read_text())
    power = report.get("power_connectivity", {})
    print(report.get("status"), power.get("status"), report.get("error", ""))
    return (proc.returncode == 0 and report["status"] == power.get("status") == "match"
            and not power["unchecked_expected_pins"] and not power["excluded_pins"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-only", action="store_true")
    args = parser.parse_args()
    check()
    OUT.mkdir(exist_ok=True)
    if not args.compare_only:
        with (OUT / "extract.json").open("x") as fp:
            subprocess.run([
                "klt", "extract", ROUTE / "npu_top.gds", "--deck", "sg13g2",
                "--abstract-cells", "sg13g2_*", "--abstract-cells", SRAM,
                "--def-net-names", "--def-pins", ROUTE / "npu_top.def",
                "--format", "json", "--progress", "--omit-dead-metal",
                "-o", OUT / "extracted.spice",
            ], stdout=fp, check=True)
    raise SystemExit(0 if compare() else 1)
