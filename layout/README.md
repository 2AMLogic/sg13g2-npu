# Physical verification

Run from the repository root with the tools and full IHP checkout in
[the route instructions](../flow/par/README.md). All checks use the GDS
streamed out from the same route, with the four SRAM layouts present.
The toolchain check also verifies the command list and PDK revision.

```sh
python layout/toolchain_pin.py
python layout/drc.py flow/build/par/npu_top.gds
python layout/lvs.py
klt erc --validate-spec layout/erc.json --format json
klt erc flow/build/par/npu_top.gds layout/erc.json --findings-only --compact \
    --progress --format json -o flow/build/erc.json
```

Run each check even if another reports violations. Start each run with
fresh report paths. The exit code alone is insufficient for signoff.

## DRC

`drc.py` runs the four KLayout decks selected by the PDK's
`run_drc.py --antenna` at the pinned revision. They cover the main tables
(including FEOL, BEOL, angle, off-grid, pin, forbidden and recommended
rules), antenna, density and maximal checks. The native engine emits one
JSON report per deck and keeps the KLayout marker databases in
`flow/build/drc/`. Check the reported rule categories and coverage.
`coverage_unknown` leaves a gap even with zero markers.

The fifth run uses klt's curated `sg13g2` subset. It cannot certify the
full IHP rule set. The JSON summary counts every hit and shows up to 100 examples.
The per-rule checkpoint in `curated.ndjson` retains all markers. To rerun one deck use `--deck main`, `antenna`,
`density`, `maximal` or `curated` with a fresh `--out` directory.
Never subtract a standalone SRAM result from the routed count.

## Gate-level LVS

`lvs.py` extracts interconnect from the merged GDS with `klt extract`.
Both the standard cells and SRAM are pin-level black boxes. In-cell text
locates the pins. The routed DEF declares the external pins.
The macro's GDS and CDL use angle brackets for bit indices. The script
spells these as square brackets in the two SRAM subcircuit headers for
the Verilog reader. It checks both pin lists against the LEF without
reordering, changing instance calls or editing the GDS. The reference
uses the routed Verilog, the standard-cell library and the macro pin order
from the selected CDL. Require both a signal match and a power match with
all expected pins checked.

## Supply ERC

`erc.json` declares VDD and VSS from Metal1 through both TopMetal levels.
The `same_net_as` entries require the macro labels to share their intended
grid. In NWell the tap uses Activ excluding pSD. In its complement the
substrate tap uses Activ with pSD. Each requires Cont to Metal1.
The findings-only run checks connections and ties. Antenna checks use
the dedicated native deck above.

```sh
jq -e '
  .erc_status == "clean" and .erc_findings == [] and
  (.erc_coverage | .missing_tie_checked == true and
    (.checked | contains(["erc.missing_tie:[\"nwell_tap\"]",
                          "erc.missing_tie:[\"substrate_tap\"]"]))) and
  ([.nets[] | select(.matched_islands == 1) | .name] | sort ==
    (["VDD","VSS","VDD!","VDDARRAY!","VSS!"] | sort))
' flow/build/erc.json
```
