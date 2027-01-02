# Four-bank physical verification

**Signoff remains open. 100 MHz target not met.** The
[#15 route](../flow/par/closure.md) fails density. Adding fill changes
the layout and requires a new clock decision under
[§5.2](../spec/target-spec.md#52-frequencies).
[DR-0003](../spec/decision-records/DR-0003-filled-clock.md) is a proposal.
No waiver or area claim is in effect. On the filled GDS the main, density
and antenna decks are clean, gate-level LVS matches and supply ERC is
clean. The maximal deck reports [11 markers](#other-native-decks).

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

The first [antenna database](../flow/par/records/20270101T191111Z/drc/antenna/report.lyrdb.gz)
has all 31 expected categories and no markers, but that run
[timed out](../flow/par/records/20270101T191111Z/drc/antenna-run.log.gz)
without a klt verdict. The [batch run](../flow/par/records/20270101T221140Z/record.json)
on the same GDS completed in 594 s with 6.1 GiB peak memory. Its
[report](../flow/par/records/20270101T221140Z/drc/antenna.json.gz) returned
`clean`, zero violations and all 31 expected categories checked. The
[database](../flow/par/records/20270101T221140Z/drc/antenna/report.lyrdb.gz)
contains no SRAM or other markers.

The [maximal deck](../flow/par/records/20270101T235330Z/drc/maximal.json.gz)
completed in 5,184 s with 4.5 GiB peak memory and all 272 expected
categories checked. It returned `violations` with **11 markers**. The
[database](../flow/par/records/20270101T235330Z/drc/maximal/report.lyrdb.gz)
lists every one. No waiver is claimed for either rule. This
[later record](../flow/par/records/20270101T235330Z/record.json) supersedes the
earlier batch record's entry for the job, which was still running then.

| Rule | Markers | Cell | Attribution |
|---|---:|---|---|
| `NW.d` | 8 | `npu_top` | Block-level row ends, about 12 µm outside the SRAM outlines |
| `M2.c1` | 3 | `RM_IHPSG13_2P_ROWDEC8` | IHP SRAM row decoder. One marker in each of three cell variants, two placements each |

`M2.c1` requires 0.05 µm Metal2 endcap enclosure of Via1. Only the
maximal deck checks it. The three markers lie in unmodified macro
geometry, and the first placement of each falls inside an SRAM outline.
They count as violations. The [isolated SRAM control](README.md#isolated-sram-control)
never ran this deck.

### NW.d at cut row ends

`NW.d` requires 0.31 µm between NWell and external N+Activ outside
ThickGateOx. Only the maximal deck checks it. The 590 main categories
omit it. [well_ties.py](well_ties.py) measures the merged geometry at
each `NW.d` marker of a deck database. All eight
[sites](../flow/par/records/20270101T221140Z/nwd/sites.json) have the same shape.
They lie at x = 64.08, 773.52, 1023.12 and 1732.56 µm for both
y = 438.09 and 1670.37 µm, about 12 µm outside the SRAM outlines.

At each site a standard-cell row cut by an SRAM keepout ends below a
row that continues. The two rows share one NWell, which therefore has a
concave corner 0.24 µm below the continuing row's n-well tie. That
N+Activ strip lies entirely inside NWell with 0.24 µm enclosure, the
`NW.e` minimum. No site has ThickGateOx or an SRAM marker layer. The
deck measures NWell against all thin-oxide N+Activ and reports the
corner-to-tie distance. Whether a tie inside the well counts as external
N+Activ is a question for the PDK. The markers count as violations here.
The unfilled #15 GDS measures the same at all eight sites, so fill did
not create them. klt names fill cells as the source of seven markers
because their bounding boxes cover those sites.

```sh
python layout/well_ties.py flow/build/par/npu_top.gds flow/build/batch/maximal/drc/maximal/report.lyrdb
```

A [40 µm clip](../flow/par/records/20270101T221140Z/nwd/clip.py) around
the first site reproduces one `NW.d` marker in the
[pinned maximal deck](../flow/par/records/20270101T221140Z/nwd/clip-maximal.json.gz).
Extending NWell 0.07 µm below the continuing row, from the cut row's end
along the keepout, [removes it](../flow/par/records/20270101T221140Z/nwd/patched-maximal.json.gz).
Every other rule count is unchanged in both the maximal and
[main](../flow/par/records/20270101T221140Z/nwd/patched-main.json.gz) decks.
Those other counts come from shapes cut at the clip boundary and carry
no verdict for the chip. The extension is a candidate for one site. It
is absent from the GDS under test. Applying it changes the layout and
requires every gate again. No waiver is claimed.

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

The [batch ERC run](../flow/par/records/20270101T221140Z/erc/erc.json.gz)
on a 128 GiB instance finished in 1,549 s with 10.9 GiB peak memory.
`erc_status` is `clean` with zero findings across 757,077 nets and
443,610 gates. VDD, VSS, `VDD!`, `VDDARRAY!` and `VSS!` each match one
island. VDD, `VDD!` and `VDDARRAY!` share one island, as do VSS and
`VSS!`. `erc_coverage.missing_tie_checked` is true and both
`erc.missing_tie` classes are in `checked`. The substrate class also
appears under `checked_by_well_assertion`, because the
[specification](erc.json) defines its region as the complement of NWell.
`erc.supply_short` is inapplicable without a declared substrate
isolation. A findings-only run grades no antenna level. klt therefore
reports `status: not_checked` and exits 4 when there are no findings.
The job script at the submitted commit counted that exit as a failure.
[batch.py](batch.py) now applies the [report conditions](README.md#supply-erc)
instead, and the archived verdict is recomputed from the report.

The [batch LVS run](../flow/par/records/20270101T221140Z/lvs/lvs.json.gz)
finished in 3,439 s with 6.9 GiB peak memory.
[Extraction](../flow/par/records/20270101T221140Z/lvs/extract.json.gz)
wired 328,773 black-box instances of 54 cell types into
[63,968 nets](../flow/par/records/20270101T221140Z/lvs/extracted.spice.gz)
with no devices. Each SRAM resolves all 383 pins from its in-cell
labels. `klt lvs` reports `status: match` and
`power_connectivity.status: match` with zero errors, zero power
findings and no unchecked or excluded expected pins. Standard cells and
SRAMs are compared as pin-level black boxes, so device bodies are
unchecked. The report also carries 34 warnings.

| Warning category | Count | Effect |
|---|---:|---|
| `topology.power_only_pruned` | 1 | Removes `sg13g2_fill_1` and `sg13g2_fill_2`, which have only supply pins, from the layout side |
| `topology.top_level_pins_anchored` | 1 | Anchors 60 top-level pins by name. VDD and VSS exist only in the layout |
| `topology.reference_port_alias_joined` | 32 | Joins each `wb_dat_o` port to the `u_host.wb_dat_o` net it is assigned from |

**The 32 `wb_dat_o` pins are compared as internal nets.** Extraction
keyed those DEF pins by net name, found no matching label and promoted
62 of 94 declared pins. The stream labels each pin shape with the pin
name. Their nets match, but this verdict does not cover their pin
labels. See [klayout-tools#12590](https://github.com/2AMLogic/klayout-tools/issues/12590).
The supply-pin set of the single SRAM master has no second master to
corroborate it. The [request](lvs.json) names the expected net of each
supply pin explicitly.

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

The [earlier follow-up](../flow/par/records/20270101T213035Z/record.json)
stopped all four open checks under memory pressure. The
[batch record](../flow/par/records/20270101T221140Z/record.json) and its
[maximal follow-up](../flow/par/records/20270101T235330Z/record.json) reran
them as [separate jobs](README.md#batch-runs) on the same GDS, DEF and
reference hashes, with the same PDK, klt and native KLayout 0.30.12.

| Check | Batch result on GDS `6571ed5689b7…` | Still open |
|---|---|---|
| Antenna | `clean`, zero markers, 31 of 31 categories | Nothing on this GDS |
| Maximal | `violations`, 11 markers, 272 of 272 categories | Eight `NW.d` markers at row ends and three `M2.c1` markers in the SRAM row decoder |
| LVS | `match` for signals and power, zero errors, no unchecked or excluded pins | Labels of the 32 `wb_dat_o` pins, which extraction left unpromoted |
| ERC | `clean`, zero findings, one island per supply, both tie classes checked | `erc.supply_short` is inapplicable to this specification |

Signoff stays open.

- **Maximal deck.** The eight `NW.d` markers need a layout change or a
  waiver. The three `M2.c1` markers lie in IHP macro geometry and need a
  waiver or a different macro. Each waiver needs its own
  [§6](../spec/target-spec.md#6-physical-signoff-r7) decision record.
  An NWell change alters the GDS. The four native decks, LVS, ERC, the
  stream audits and the power trace then repeat on the new GDS.
- **Timing.** Slow setup misses 10 ns by 2.038569 ns.
  [DR-0003](../spec/decision-records/DR-0003-filled-clock.md) is a
  proposal and covers GDS `6571ed5689b7…` only. Sensitivity to floating
  fill capacitance is unmeasured.
- **Area.** The measured area field stays empty until DRC is clean on
  the final GDS.

Any change to the geometry requires repeating all gates, including
timing. Preserve the full SRAM hierarchy and the independent category
lists.
