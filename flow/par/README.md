# Four-bank NPU place and route

The request places four `RM_IHPSG13_2P_1024x32_c2_bm_bist` instances in a
1,800 × 1,700 µm die. The lower banks are mirrored about X. Each bank has
a 12 µm keepout. `floorplan.py` clips the CoreSite rows before PDN generation
so that no Metal1 row rails cross an SRAM. Via stacks connect Metal1 to
Metal4. Metal5 straps cross the SRAM's vertical Metal4 supply pins and
connect to both TopMetal layers. The block terminals are on TopMetal2.
This library has built-in taps and no tapcell or endcap masters.

## Reproduce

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
python flow/synth/run.py
python flow/par/floorplan.py
klt place-and-route flow/par/place-and-route.json --pdk ihp-sg13g2 \
    --pdk-root flow/build/pdk --format json > flow/build/par-response.json
```

The [first checkpoint](records/20270101T0249Z/record.json) reproduced
[klayout-tools#12389](https://github.com/2AMLogic/klayout-tools/issues/12389).
The saved DEF includes unplaced logic. The replay checks its hash and
merges it in a separate output directory. At `d79d5c84`, KLayout reads
back [four placed SRAMs](records/20270101T062559Z/record.json) with all
174 descendant cell names, including the
eight defined empty leaves. The replay only tests stream-out.

## Implementation attempts

The [first route](records/20270101T072202Z/record.json) used the original
synthesis mapping with one tie-high and one tie-low driver. Global routing
had zero overflow. The initial detailed route had 52,073 markers and the
first repair pass left 25,513. The second pass still reported 24,720 at
60% when this attempt was stopped to give the second implementation time
to finish. Those are intermediate counts. No final route was written.

The [second build](records/20270101T074806Z/record.json) distributes the
constant loads across 4,475 tie-high and 892 tie-low cells. It bounds the initial detailed route to three repair iterations
and measures antenna violations without a further route pass. All DRC
and antenna checks still apply. Use a fresh build directory with the same
PDK and tool setup. The request differs in just these two limits.

```sh
python flow/synth/run.py --distribute-ties
python flow/par/floorplan.py
jq '.route_detailed_iterations = 3 | .max_antenna_repair_iterations = 0' \
    flow/par/place-and-route.json > flow/build/distributed.json
klt place-and-route flow/build/distributed.json --pdk ihp-sg13g2 \
    --pdk-root flow/build/pdk --format json > flow/build/par-response.json
```

To test power on the clock-tree checkpoint alone, run
`flow/par/power.sh --cts`. Its reports go to `flow/build/power-cts/`.
For both builds all 448 Metal4 figures connected, and zero crossed.
Removing the 288 Via4 drops to bank 0's `VDDARRAY!` isolated all 32 figures
on that terminal. Both the pin audit and OpenROAD flagged the fault.

The second clock-tree [netlist replay](records/20270101T074806Z/simulation/summary.json)
passed 23 cases with the eight skips described below. To repeat that run,
decompress `npu_top.cts.v.gz` into `flow/build/distributed-cts/npu_top.v`
and invoke `simulate.py` on it. A clock-tree result is only applicable to
the routed Verilog if both files are byte-identical. Power connectivity
and extracted timing still need separate checks on the final database.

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
