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

### Merged layout

The [merged verification record](../flow/par/records/20270101T085543Z/record.json)
uses the same GDS hash as the routed record. The klt floorplan supply
procedure found zero open or crossed logical bindings on the routed
database and again after the physical break. The grid and pin checks
caught the break. The [Metal2 overlaps](../flow/par/README.md#signal-shorts-at-the-power-grid)
remain disqualifying.

The partial [curated checkpoint](../flow/par/records/20270101T085543Z/curated-partial.json)
covers three of 68 rules. All 139,264 markers for `nwell.enclosing.pactiv.1`
trace to SRAM geometry, 34,816 per bank. The source cells were
`RM_IHPSG13_2P_BITKIT_16x2_SRAM` (122,880) and
`RM_IHPSG13_2P_BITKIT_CELL_SUB` (16,384). The run stopped under memory
pressure to allow the native decks to proceed. The remaining 65 rules
have no verdict.

The IHP [density database](../flow/par/records/20270101T085543Z/density.lyrdb.gz)
contains 59 markers on `npu_top`. Eight global minima failed, one each
for `AFil.g`, `M1.j` through `M5.j`, `TM1.c` and `TM2.c`. The 51 local
windows comprise 12 `M2Fil.h`, seven `M3Fil.h`, 16 `M4Fil.h` and 16
`M5Fil.h`. These windows include geometry outside the SRAMs.

The density run produced the KLayout database before the klt JSON
summary was interrupted. The IHP main, antenna and maximal decks are
incomplete. The [post-route pin audit](../flow/par/records/20270101T085543Z/npu_top_post_route_progress.json.gz),
[ERC](../flow/par/records/20270101T085543Z/erc-run.log.gz) and
[layout extraction](../flow/par/records/20270101T085543Z/lvs-run.log.gz)
are incomplete too. LVS comparison never ran. No findings were waived.

### Isolated SRAM control

The [isolated control](../flow/par/records/20270101T065814Z/record.json)
attributes all 321,662 curated markers by source cell. The compressed JSON
retains every coordinate and hierarchy path. The counts are for a single
unmodified IHP master. No waivers were applied.

| Curated rule | Markers | Source in the master |
|---|---:|---|
| `activ.enclosing.cont.1` | 282,750 | BITKIT cells, corners, edges and taps, plus 54 in `RSC_IHPSG13_CDLYX1` |
| `nwell.enclosing.pactiv.1` | 34,816 | `BITKIT_16x2_SRAM` and `BITKIT_CELL_SUB` |
| `nwell.space.nactiv.1` | 4,096 | `COLUMN_256` |

The IHP main and antenna decks each returned zero markers and
`coverage_unknown` on this control. The [earlier IHP run](../flow/par/records/20270101T0249Z/record.json)
also checked density and found one each of `M5.j`, `TM1.c` and `TM2.c`.
A stand-alone density window differs from a window on the integrated die.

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
