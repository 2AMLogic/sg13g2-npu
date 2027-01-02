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
TOP = "npu_top"
TOP_HEADER = re.compile(rf"^\.subckt\s+{TOP}\s.*(?:\n\+.*)*", re.M | re.I)
DEF_PIN = re.compile(r"-\s+(\S+)\s+\+\s+NET\s+(\S+)(.*?);", re.S)
DEF_PLACED = re.compile(r"\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)")


def header(text, pins):
    """Only change <bit> to [bit] in the SRAM formal pin list, in place."""
    match, = HEADER.finditer(text)
    normalized = re.sub(r"<(\d+)>", r"[\1]", match.group())
    actual = normalized.replace("\n+", " ").split()[2:]
    if len(actual) != len(pins) or set(actual) != pins:
        raise ValueError(f"{SRAM} terminal mismatch against LEF: {set(actual) ^ pins}")
    return normalized


def def_pins(text):
    """Return {pin: (net, x µm, y µm)} from the PINS section of a DEF."""
    units = int(re.search(r"UNITS\s+DISTANCE\s+MICRONS\s+(\d+)", text).group(1))
    section = re.search(r"^PINS\s+(\d+)\s*;(.*?)^END PINS", text, re.S | re.M)
    pins = {}
    for name, net, rest in DEF_PIN.findall(section.group(2)):
        placed = DEF_PLACED.search(rest)
        pins[name] = (net, *(int(v) / units for v in placed.groups())) if placed else (net, None, None)
    if len(pins) != int(section.group(1)):
        raise ValueError(f"Read {len(pins)} of {section.group(1)} DEF pins")
    return pins


def promote(netlist, extract, pins):
    """Make a top-level pin of each labelled net that extraction left internal.

    klt extract looks for a DEF pin's label under its DEF net name. A port
    that the routed Verilog assigns from an internal net has another name
    there, so the pin stays internal and LVS compares no label for it. The
    layout label decides here. Each unpromoted DEF pin must have exactly
    one label, at its DEF position, on the net that the DEF names for it.
    """
    nets = extract["nets"]
    promoted = {net["name"] for net in nets if net["pin"]}
    names = {net["name"] for net in nets}
    found, renames = [], {}
    for pin, (def_net, x, y) in pins.items():
        if pin in promoted:
            continue
        labelled = [(net, label) for net in nets for label in net.get("label_positions_um") or []
                    if label["text"] == pin]
        if len(labelled) != 1:
            raise ValueError(f"{pin}: {len(labelled)} labels in the layout")
        net, label = labelled[0]
        # klt writes the DEF net a.b\\[1\\] as a_b[1].
        expected = re.sub(r"[^\w\[\]]", "_", def_net.replace("\\", ""))
        if net["name"] != expected or net["pin"] or (label["x_um"], label["y_um"]) != (x, y):
            raise ValueError(f"{pin}: label on {net['name']} at {label}, DEF has {def_net} at {(x, y)}")
        if pin in names or net["name"] in renames:
            raise ValueError(f"{pin}: name already in use")
        renames[net["name"]] = pin
        found.append({"pin": pin, "def_net": def_net, "layout_net": net["name"],
                      "label_um": [label["x_um"], label["y_um"]], "def_um": [x, y]})
    if not renames:
        return netlist, found
    match, = TOP_HEADER.finditer(netlist)
    end = netlist.index(f"\n.ENDS {TOP}", match.end())
    body, uses = [], dict.fromkeys(renames, 0)
    for line in netlist[match.end():end].split("\n"):
        if any(name in line for name in renames):
            tokens = line.split(" ")
            for index, token in enumerate(tokens):
                if token in renames:
                    uses[token] += 1
                    tokens[index] = renames[token]
            line = " ".join(tokens)
        body.append(line)
    unused = [name for name, count in uses.items() if not count]
    if unused:
        raise ValueError(f"Nets absent from the {TOP} body: {unused[:5]}")
    header = match.group() + "".join(f"\n+ {pin}" for pin in renames.values())
    return netlist[:match.start()] + header + "\n".join(body) + netlist[end:], found


def accepted(report):
    """Signals and power match, no supply pin is left out and every reference port has a layout pin."""
    power = report.get("power_connectivity") or {}
    pins = report.get("pin_set_difference") or {}
    return (report.get("status") == power.get("status") == "match"
            and power.get("unchecked_expected_pins") == [] and power.get("excluded_pins") == []
            and pins.get("reference_only_pins_count") == 0)


def compare():
    # The macro GDS and CDL use A_ADDR<9>, whereas klt's Verilog bus
    # binding and the LEF use A_ADDR[9]. Neither side reorders terminals.
    lef = (LIB / f"lef/{SRAM}.lef").read_text()
    pins = set(re.findall(r"^\s*PIN\s+(\S+)", lef, re.M))
    cdl = (LIB / f"cdl/{SRAM}.cdl").read_text()
    (OUT / "sram.cdl").write_text(header(cdl, pins) + "\n.ENDS\n")
    original = (OUT / "extracted.spice").read_text()
    decl = header(original, pins)
    layout, outputs = promote(HEADER.sub(lambda _: decl, original),
                              json.loads((OUT / "extract.json").read_text()),
                              def_pins((ROUTE / "npu_top.def").read_text()))
    (OUT / "layout.spice").write_text(layout)
    (OUT / "pins.json").write_text(json.dumps({"promoted_from_labels": outputs}, indent=2) + "\n")
    result = OUT / "lvs.json"
    with result.open("x") as fp:
        proc = subprocess.run(["klt", "lvs", HERE / "lvs.json", "--format", "json"], cwd=HERE, stdout=fp)
    report = json.loads(result.read_text())
    print(report.get("status"), report.get("power_connectivity", {}).get("status"), report.get("error", ""))
    return proc.returncode == 0 and accepted(report)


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
