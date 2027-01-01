# Four-bank physical verification

**Signoff remains open. 100 MHz target not met.** The
[#15 route](../flow/par/closure.md) fails density. Adding fill changes
the layout and requires a new clock decision under
[§5.2](../spec/target-spec.md#52-frequencies).
[DR-0003](../spec/decision-records/DR-0003-filled-clock.md) is a proposal.
No waiver or area claim is in effect.

## Inputs

The [original run](../flow/par/records/20270101T184906Z/record.json) uses the five decompressed exports
of [#15](../flow/par/records/20270101T143424Z/record.json), including GDS `f5b1757e66f7…`. The
[filled run](../flow/par/records/20270101T191111Z/record.json) uses its own
[DEF](../flow/par/records/20270101T191111Z/npu_top.def.gz), [GDS](../flow/par/records/20270101T191111Z/npu_top.gds.gz) and
[SPEF](../flow/par/records/20270101T191111Z/npu_top.spef.gz). OpenROAD exported byte-identical
[routed Verilog](../flow/par/records/20270101T143424Z/npu_top.v.gz) from the filled database.
The [hierarchy](../flow/par/records/20270101T191111Z/hierarchy.json) contains the same four transformed
SRAMs and all 174 descendants of the pinned master. Both runs use
`npu_top` at `ARRAY_N=8`, the same pinned RTL, klt `d79d5c84`, IHP
`5cccb161`, KLayout Python 0.30.14 and native KLayout 0.30.12. The native
engine differs from klt's tested 0.30.14. The JSON records its binary hash.

## Density

The [original database](../flow/par/records/20270101T184906Z/drc/density/report.lyrdb.gz) has **66**
markers. Eight cover the whole die and 58 cover local windows. All
are on `npu_top`. None is confined to an SRAM. The
[report](../flow/par/records/20270101T184906Z/drc/density.json.gz) from the original runner has unknown
execution coverage. Its failures still count. The earlier 59-marker
database belongs to [a different layout](README.md#merged-layout).

| Layer | Global range (%) | #15 (%) | Filled (%) | Failed local windows on #15 |
|---|---:|---:|---:|---:|
| Activ | 35–55 | 32.99 | 35.70 | 0 |
| GatPoly | ≥15 | 18.28 | 18.28 | 0 |
| Metal1 | 35–60 | 28.26 | 37.34 | 0 |
| Metal2 | 35–60 | 22.00 | 38.25 | 16 |
| Metal3 | 35–60 | 23.84 | 42.41 | 10 |
| Metal4 | 35–60 | 20.47 | 42.62 | 16 |
| Metal5 | 35–60 | 6.77 | 37.81 | 16 |
| TopMetal1 | 25–70 | 5.74 | 34.64 | 0 |
| TopMetal2 | 25–70 | 5.76 | 34.89 | 0 |
| LBE | ≤20 | 0.00 | 0.00 | 0 |

The [first measured fill trial](../flow/par/records/20270101T191111Z/trial/low/density.json.gz) left
two `M4Fil.h` markers. The 800 µm windows starting at (400, 400) and
(800, 400) µm measured 23.915% and 24.485%. Reducing the pitch of
the 2.8 µm Metal4 squares from 4.25 to 3.60 µm cleared both windows.
The final GDS has 352,516 metal fill rectangles across seven layers.

Both [sparse](../flow/par/records/20270101T191111Z/drc/low/density.json.gz) and
[dense](../flow/par/records/20270101T191111Z/drc/high/density.json.gz) controls passed. They fired 88
and 106 markers on independent fixtures. On GDS `6571ed5689b7…` both
reports are clean and the union covers all 37
[density categories](README.md#checking-native-coverage).

## Other native decks

The [main deck](../flow/par/records/20270101T191111Z/drc/main.json.gz)
returned `clean`, zero violations and all 590 expected categories
checked. Its [database](../flow/par/records/20270101T191111Z/drc/main/report.lyrdb.gz)
contains no SRAM or other markers.

The [antenna database](../flow/par/records/20270101T191111Z/drc/antenna/report.lyrdb.gz)
has all 31 expected categories and no markers. The archive tests compare
both databases directly with the independent inventories. The first
antenna run [timed out](../flow/par/records/20270101T191111Z/drc/antenna-run.log.gz)
after KLayout wrote its database. This leaves the klt verdict open.
The 21:31 UTC snapshot also has no verdict for the maximal deck.

## Connectivity checks

[Gate-level LVS](README.md#gate-level-lvs) uses standard-cell and SRAM
black boxes. Both the signal and power comparisons must match, with all
SRAM pins covered. [Supply ERC](README.md#supply-erc) includes the full
stack and both tap classes. The [specification check](../flow/par/records/20270101T191111Z/erc-spec.json)
confirms eight stack entries, seven via types, five rail names and two
ties. A valid specification alone leaves connectivity unverified.
The first [LVS](../flow/par/records/20270101T191111Z/lvs/first-attempt.log.gz)
and [ERC](../flow/par/records/20270101T191111Z/erc/first-attempt.log.gz)
runs stopped during extraction under sustained memory pressure.

## Routing and power

The [single-threaded OpenROAD replay](../flow/par/records/20270101T191111Z/check3.log.gz)
reports a routed design, an empty
[router DRC report](../flow/par/records/20270101T191111Z/check_drc.rpt.gz)
and [zero antenna violations](../flow/par/records/20270101T191111Z/check_antenna.rpt.gz)
on nets and pins. The DEF and Verilog match the
[separate export](../flow/par/records/20270101T191111Z/export/run.log.gz).
OpenROAD still skips `LEF58_ENCLOSURE` without `CUTCLASS` (DRT-0349).
The first attempt exceeded its 4 GiB memory limit. The second was
stopped during heavy swapping. The completed run used an 8 GiB limit.

The [original P&R request](../flow/par/records/20270101T143424Z/closure.json)
requires connected supplies.
The [response](../flow/par/records/20270101T143424Z/par-response.json.gz) reports `power.pdn: true`.
The DEF outside `FILLS` and all original stream geometry are unchanged.

The [filled grid trace](../flow/par/records/20270101T191111Z/power/endpoints.json) reaches 438 VDD and
439 VSS Metal1 rails from TopMetal2 via TopMetal1 and the lower metal
and via stack. On **each** of banks 0, 1, 2 and 3, VDD reaches 40/40
`VDD!` and 32/32 `VDDARRAY!` Metal4 figures. VSS reaches 40/40 `VSS!`
figures. There are no crossings. Removing 288 Via4 contacts from a copy
disconnects [only bank 0's VDDARRAY!](../flow/par/records/20270101T191111Z/power/open.json). The
[independent grid check](../flow/par/records/20270101T191111Z/power.log.gz) names the same pin and
continues to pass VSS. The logical binding check reports zero unconnected
or crossed supplies on both [intact](../flow/par/records/20270101T191111Z/power/intact-bindings.log.gz)
and [broken](../flow/par/records/20270101T191111Z/power/open-bindings.log.gz)
copies. Removing vias leaves the logical net assignments unchanged.

The [fresh stream audit](../flow/par/records/20270101T191111Z/pin-audit.json.gz)
checked 62,525 of 63,964 routed signal names with zero opens. Its
overall status is `unchecked`. The 1,440 ambiguous pin labels, 360 per
bank, cause the tool to skip 1,439 entire nets. The audit matches
the original except for input file sizes and elapsed time.
Using this same skipped-net list from #15, the
[merged-layout check](../flow/par/records/20270101T191111Z/gds-power.json)
finds no signal-to-supply shorts. It probes all 2,883 terminals of the
1,439 skipped nets, including both ends of each connection. It finds
no opens. The [in-memory control](../flow/par/records/20270101T191111Z/open.json)
removes Via1 at (691680, 451500) nm and identifies only
`sram_buf_24277/A` on `sram_net_24277`.

## Routed functional checks

The [four simulation groups](../flow/par/records/20270101T191111Z/simulation/summary.json)
ran the exported Verilog against the PDK functional models at zero delay
with Icarus 13.0, cocotb 2.0.1 and seed 4. All 23 distinct tests passed
byte-exactly with zero failures. The eight skips match
[§2.4](../spec/target-spec.md#24-golden-model-and-checks-r4).
Four shared-bank boundary cases apply only at 4 × 4. The three
same-cycle STATUS precedence tests and one requantizer latency test
depend on internal RTL signals lost in flattening. For those four
behaviors only the [RTL receipt](../verification/records/20270101T130043Z-6dc539de/record.json)
provides coverage. See the [individual reasons](../flow/par/closure.md#functional-checks).

## Extracted timing

The [100 MHz](../flow/par/records/20270101T191111Z/timing/summary.json) and
[50 MHz](../flow/par/records/20270101T191111Z/timing-50/summary.json) sweeps re-extracted nominal RC
from the filled database and used the
[same constraints and Liberty pairs](../flow/par/closure.md#extracted-timing).
This includes the 2 ns input and output delays, zero uncertainty, ideal
ports and the fast −40 °C cell / −55 °C SRAM pairing. The SPEF matches
#15 except for its date. This extraction shows no timing change from
OpenDB fill. Sensitivity to floating fill capacitance remains unverified.

| View | 10 ns setup slack (ns) | 20 ns setup slack (ns) | Hold slack at both periods (ns) |
|---|---:|---:|---:|
| Slow | −2.038569 | +7.961431 | +0.037329 |
| Typical | +1.867863 | +11.867864 | +0.099349 |
| Fast | +4.077963 | +14.077963 | +0.055160 |

[Slow setup](../flow/par/records/20270101T191111Z/timing/slow.log.gz) fails at all 32 `wb_dat_o`
outputs with TNS −59.773026 ns. Bank 3's clock arrives at 1.086623 ns.
The SRAM takes 7.474858 ns to reach `A_DOUT[28]`, and the path to
`wb_dat_o[28]` takes 1.477088 ns more. Arrival is 10.038569 ns against
an 8 ns deadline. All other TNS values and electrical violation counts
are zero. Both sweeps check 4,475 clock pins including all eight SRAM
clocks. The 20 ns sweep passes §5.1. **100 MHz target not met.**

On a separate copy, the default [setup repair](../flow/par/records/20270101T191111Z/placement/repair.log.gz)
crashed in the global router while considering buffer removal. The
[second attempt](../flow/par/records/20270101T191111Z/placement/resize.tcl) allowed sizing and pin swaps,
targeted all failing endpoints at 10 ns and legalized placement.
The [placement estimates](../flow/par/records/20270101T191111Z/placement/resize.log.gz) improved from
−2.534624 to −2.517195 ns worst slack after resizing 54 instances. All
32 outputs still failed. This attempt uses estimated Metal2 data and
Metal3 clock RC. Its [netlist](../flow/par/records/20270101T191111Z/placement/attempt.v.gz) was discarded
for implementation. It has no routed signoff claim.

## Reproduction

Start with the [toolchain and fill steps](README.md#four-bank-fill).
Keep the unfilled build for comparison. In a fresh worktree with the
same PDK and tools, put the filled GDS and OpenDB database at
`flow/build/par/npu_top.gds` and `flow/build/par/npu_top_route.odb`.
Use fresh output paths for each run. Run the independent checks even
if another command reports a failure.

```sh
openroad -threads 1 -no_init -exit layout/check_route.tcl
flow/par/power.sh
openroad -no_init -exit flow/par/records/20270101T085543Z/intact-bindings.tcl
openroad -no_init -exit flow/par/records/20270101T085543Z/open-bindings.tcl
python flow/par/timing.py --also-50mhz
openroad -threads 2 -no_init -exit flow/par/records/20270101T191111Z/placement/resize.tcl
python flow/par/simulate.py flow/build/par/npu_top.v --jobs 1
python layout/pins.py
route=flow/build/par
python flow/par/gds_power.py "$route/npu_top.def" "$route/npu_top.gds" --pins "$route/pin-audit.json"
python flow/par/gds_power.py "$route/npu_top.def" "$route/npu_top.gds" --pins "$route/pin-audit.json" --remove-via VIA_Via1_XY 691680 451500
```

Run the [four native DRC decks, LVS and ERC](README.md) on that build.
Use the separate [export script](../flow/par/records/20270101T191111Z/export/replay.tcl) with an empty
`export/` directory to isolate the OpenROAD antenna and netlist checks.
The 100 MHz sweep exits 1 on the setup miss. The pin audit exits 1
when there are unresolved nets. The injected Via1 open must also exit 1.

## Remaining signoff work

The [follow-up logs](../flow/par/records/20270101T213035Z/record.json)
use the same filled GDS, DEF and reference hashes. The builder stopped the unfinished native runs and extraction before
the deadline. None of the following checks has a passing verdict.

| Check | Last completed work | Missing evidence |
|---|---|---|
| [Antenna retry](../flow/par/records/20270101T213035Z/drc/antenna.log.gz) | Initial database has all 31 names and zero markers | Completed klt report and coverage assertion |
| [Maximal](../flow/par/records/20270101T213035Z/drc/maximal.log.gz) | Loaded the full stream in deep mode | Marker count, attribution and coverage of the 272 expected categories |
| [LVS](../flow/par/records/20270101T213035Z/lvs-run.log.gz) | Wired 328,773 black boxes, joined their pins and completed the tied-pin check | Final extraction, gate-level signal comparison and power comparison |
| [ERC](../flow/par/records/20270101T213035Z/erc-run.log.gz) | Completed the gate loop over 757,077 nets and the net findings stage | Completed tie extraction, both missing-tie checks and the final island and finding counts |

ERC exhausted memory in `erc_ties.py` while intersecting contact and
target regions during tie extraction. The retry ran under a 12,058,624 KiB
virtual memory limit. The tool returned no report. Do not infer a
clean result from the completed gate loop. LVS stopped in
`netlist_postprocess`. It produced no SPICE export and the comparison
never started.

Replay the open checks separately on a host with room for their working
sets. These runs experienced sustained swapping. Preserve the full SRAM
hierarchy and the independent category lists. Any change to the geometry
requires repeating all gates, including timing.
