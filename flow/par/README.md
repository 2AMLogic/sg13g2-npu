# Four-bank NPU place and route

The request places four `RM_IHPSG13_2P_1024x32_c2_bm_bist` instances in a
1,800 × 1,700 µm die. The lower banks are mirrored about X. Each bank has
a 12 µm keepout. `floorplan.py` clips the CoreSite rows before PDN generation
so that no Metal1 row rails cross an SRAM. Via stacks connect Metal1 to
Metal4. Metal5 straps cross the SRAM's vertical Metal4 supply pins and
connect to both TopMetal layers. The block terminals are on TopMetal2.
This library has built-in taps and no tapcell or endcap masters.

## Detailed-route result

The [routed record](records/20270101T083330Z/record.json) includes the
[DEF](records/20270101T083330Z/npu_top.def.gz),
[merged GDS](records/20270101T083330Z/npu_top.gds.gz), Verilog, extracted
SPEF and reports. It is a **failed implementation target**. Do not use
this layout for fabrication or report it as the measured area.

OpenROAD routed all 78,890 multi-terminal signal nets. Its detailed
[report](records/20270101T083330Z/npu_top_route_drc.rpt.gz) has 762 markers.
The iteration log agrees. OpenROAD's final metric and klt's route-stage
count report 761. Both counts fail the zero-violation gate. The log also
records skipped LEF58 enclosure rules without a CUTCLASS.

| Router finding | Metal2 | Metal3 | Metal5 | Via2 |
|---|---:|---:|---:|---:|
| Short | 329 | 52 | 6 | 0 |
| Cut short | 0 | 0 | 0 | 2 |
| Metal spacing | 361 | 3 | 0 | 0 |
| Recheck | 9 | 0 | 0 | 0 |

The [SRAM marker index](records/20270101T083330Z/route-macro-markers.json)
identifies six markers overlapping bank 0, four overlapping bank 1 and three
touching the boundary of bank 3. It distinguishes location from attribution.
The [antenna report](records/20270101T083330Z/npu_top_route_antenna.rpt.gz)
lists 182 violating nets and 198 violating pins.

Both named grids passed OpenROAD's connectivity check. The DEF declares
VDD on `VDD`, `VDD!` and `VDDARRAY!`, and VSS on `VSS` and `VSS!`.
The [routed pin audit](records/20270101T083330Z/power/endpoints.json)
reaches all 448 figures. The [open control](records/20270101T083330Z/power/open.json)
isolates only bank 0's array supply and produces PSM-0039 and PSM-0069.
These checks cover the intended special wiring. The signal router still
reports five short markers involving VDD and four involving VSS.

### Signal shorts at the power grid

The [merged layout checks](records/20270101T085543Z/record.json)
confirm five distinct signal crossings at four via stacks. Each supply
short marker lies within an overlap of two Metal2 rectangles in the archived
GDS. One is a 1.020 × 0.290 µm pad common to Via1 and Via2 on a supply
stack. The other is a 0.200 µm wide vertical signal wire. The VSS pad at
(250.480, 706.860) touches two different signals.

| Router markers | Supply | Stack center (µm) | Signal | DEF lines for Via1 and wire |
|---|---|---|---|---|
| 365–366 | VDD | 104.480, 756.000 | `u_array.b_w[33][1]` | 340881, 1523013 |
| 384–385 | VSS | 250.480, 706.860 | `acc_flat[783]` | 355036, 1098969 |
| 386–387 | VSS | 250.480, 706.860 | `net20536` | 355036, 1189108 |
| 451 | VDD | 558.080, 453.600 | `acc_flat[989]` | 338949, 1103964 |
| 562–563 | VDD | 1011.680, 604.800 | `u_array.g_skew_b[7].g_delay.dly[4][1]` | 335703, 1543918 |

Marker numbers start at one in the detailed report. Line numbers refer
to the decompressed routed DEF. To reproduce the [overlap list](records/20270101T085543Z/shorts.txt),
run `python flow/par/records/20270101T085543Z/shorts.py` from the root.
This check uses the report for net names and GDS layer 10/0 for geometry.
Full extraction and LVS are still required.

### Extracted timing at 100 MHz

The [timing summary](records/20270101T083330Z/timing/summary.json) and
three logs use the constraints and clock coverage checks in [sta.tcl](sta.tcl).
All 4,471 active clock pins received both edges at every pairing. The only
unannotated drivers were `wb_adr_i[0]` and `wb_adr_i[1]`. Each is an input
with no receivers in the DEF. No driver had partial annotation.

| Pairing | Setup slack (ns) | Setup TNS (ns) | Hold slack (ns) | Slew violations | Capacitance violations |
|---|---:|---:|---:|---:|---:|
| Slow | −4.382179 | −290.716492 | +0.101434 | 12 | 21 |
| Typical | +0.862832 | 0 | +0.132865 | 1 | 23 |
| Fast | +3.816132 | 0 | +0.071059 | 0 | 24 |

The limiting setup path is from `_124140_` to `_121995_/D` at slow.
The [slow log](records/20270101T083330Z/timing/slow.log.gz) lists all
308 failing endpoints. Hold TNS was zero. OpenSTA reported no fanout or
pulse-width violations. The slow SRAM clock pins each have a 0.4 ns
minimum high pulse. The 100 MHz run fails R6. No fallback is claimed.

Recheck the report parser and its coverage guards without running OpenROAD
with `python -m unittest discover -s flow/par -p 'test_timing.py'`.

## Reproduce the distributed-tie route

Use an empty `flow/build`, Yosys 0.67, Icarus 13.0, KLayout and OpenROAD
`26Q3-1510-g6cb3f2b704` with Python support. Run from the repository root.
The full PDK is required for the GDS, CDL, OpenRCX, KLayout and cell models.

```sh
uv venv --python 3.12 .venv
. .venv/bin/activate
uv pip install -r verification/requirements.txt "$(jq -r .klt_install layout/toolchain.json)"
git clone --branch v0.3.0 --depth 1 https://github.com/IHP-GmbH/IHP-Open-PDK flow/build/pdk
python layout/toolchain_pin.py
python flow/pdk/fetch.py
python flow/par/replay.py
python flow/synth/run.py --distribute-ties
python flow/par/floorplan.py
cp flow/par/records/20270101T074806Z/distributed.json flow/build/distributed.json
klt place-and-route flow/build/distributed.json --pdk ihp-sg13g2 \
    --pdk-root flow/build/pdk --format json > flow/build/par-response.json
```

The [first checkpoint](records/20270101T0249Z/record.json) reproduced
[klayout-tools#12389](https://github.com/2AMLogic/klayout-tools/issues/12389).
The saved DEF includes unplaced logic. The replay checks its hash and
merges it in a separate output directory. At `d79d5c84`, KLayout reads
back [four placed SRAMs](records/20270101T062559Z/record.json) with all
174 descendant cell names, including the eight defined empty leaves. The replay only tests stream-out.

## Implementation attempts

The [first route](records/20270101T072202Z/record.json) used the original
synthesis mapping with one tie-high and one tie-low driver. Global routing
had zero overflow. The initial detailed route had 52,073 markers and the
first repair pass left 25,513. The second pass still reported 24,720 at
60% when this attempt was stopped to give the second implementation time
to finish. Those are intermediate counts. No final route was written.
To reproduce that attempt, omit `--distribute-ties` and pass
`flow/par/place-and-route.json` to klt in a separate build.

The [second build](records/20270101T074806Z/record.json) distributes the
constant loads across 4,475 tie-high and 892 tie-low cells. It bounds the
initial detailed route to three repair iterations
and measures antenna violations without a further route pass. All DRC
and antenna checks still apply. Check that these two limits are the
only request changes with the following command.

```sh
jq '.route_detailed_iterations = 3 | .max_antenna_repair_iterations = 0' \
    flow/par/place-and-route.json | cmp - flow/par/records/20270101T074806Z/distributed.json
```

To test power on the clock-tree checkpoint alone, run
`flow/par/power.sh --cts`. Its reports go to `flow/build/power-cts/`.
All 448 Metal4 pin figures in both builds reached their intended net.
None touched the opposite supply in the special wiring.
Removing the 288 Via4 drops to bank 0's `VDDARRAY!` isolated all 32 figures
on that terminal. Both the pin audit and OpenROAD flagged the fault.

The second clock-tree [netlist replay](records/20270101T074806Z/simulation/summary.json)
passed 23 cases with the eight skips described below. To repeat that run,
decompress `npu_top.cts.v.gz` into `flow/build/distributed-cts/npu_top.v`
and invoke `simulate.py` on it. The routed Verilog was identical
byte for byte. Its SHA-256 is
`a8c3e978aa346e2c10ae939284bebce4e65d7f74623b7a8085eeda7d6b2d2a7d`.
The power and timing runs used the final routed database.

## Check the implementation

Run the following independently after detailed routing. Keep the reports
even when a check fails. Only the full set in sections 5 and 6 of the
[target specification](../../spec/target-spec.md) can establish closure.

```sh
flow/par/power.sh
python flow/par/timing.py
python flow/par/simulate.py flow/build/par/npu_top.v
```

- **Power.** Check the P&R response for the PDN, zero unconnected and
  crossed supplies, and the routed DEF for both special nets. An
  `unmeasured` macro-pin check is a gap in klt
  ([#11837](https://github.com/2AMLogic/klayout-tools/issues/11837)).
  `power.sh` runs OpenROAD's grid checker and an independent OpenDB
  audit of every SRAM Metal4 figure. On a copy, remove the Via4 drops to
  bank 0's `VDDARRAY!` while preserving its VDD binding. Require the pin
  audit and OpenROAD to identify that open, with VSS still connected.
- **Timing.** Placement and clock-tree repair use the slow and fast
  libraries with a 50 ps hold repair margin. The STA script uses the
  nominal OpenRCX model selected in the PDK's LibreLane config and a
  single extracted SPEF across all three device pairs. The 10 ns clock,
  2 ns I/O delays and zero uncertainty are implementation assumptions.
  There are no false or multicycle paths. Check both edges at all clock
  sinks, the full setup and hold paths, electrical limits, undriven nets
  and the annotation report. Fast pairs −40 °C cells with −55 °C SRAM.
  Both libraries lack low-voltage cold and skewed-process views.
- **Simulation.** The original PDK SRAM models run with `FUNCTIONAL`.
  Icarus leaves the standard cells' delayed inputs undriven. In a scratch
  copy, `simulate.py` removes specify blocks and connects each delayed
  input directly to its port, retaining the PDK logic and primitives.
  Four Icarus processes run disjoint case lists. Each process records the
  unselected cases as skipped in its own XML. The combined summary checks
  the executed names for omissions and duplicates and reports only cases
  skipped by every process. It requires 23 runs and the eight skips in
  section 2.4. Four are 4×4 bank-boundary cases. The four RTL
  hierarchy checks for same-cycle STATUS precedence and drain/requantizer
  latency do not run on a netlist. This does not verify timing.
- **Physical verification.** Follow [the layout checks](../../layout/README.md)
  on the merged GDS. The routed area can be published only after clean
  DRC and matched LVS.
