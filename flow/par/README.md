# Four-bank NPU floorplan

The request places four `RM_IHPSG13_2P_1024x32_c2_bm_bist` instances in a
1,800 × 1,700 µm die. The lower banks are mirrored about X. Each bank has
a 12 µm placement keepout. The row-only DEF clips CoreSite rows to these
keepouts before PDN generation. OpenROAD then connects the Metal1 row rails
to Metal4 and crosses the SRAM's vertical Metal4 supply pins on Metal5.
Both TopMetal layers carry VDD and VSS.

Use the full IHP Open PDK tree at the revision in `flow/pdk/pins.json` under
`flow/build/pdk`. The synthesis-only fetch omits the GDS libraries and
KLayout technology files. With KLayout, Yosys, OpenROAD and the pinned klt
on PATH, run from the repository root.

```sh
python3 flow/pdk/fetch.py
python3 flow/synth/run.py
python3 flow/par/floorplan.py
klt place-and-route flow/par/place-and-route.json --pdk ihp-sg13g2 \
    --pdk-root flow/build/pdk --format json > flow/build/par-response.json
```

For an intermediate power check, pass the OpenDB database to the OpenROAD
Python interpreter. This checks all Metal4 port figures against the named
grid, rejects cross-connections and detects Metal1 rails entering an SRAM.
Run OpenROAD's `check_power_grid` on both nets to test grid continuity. The
`--break-copy` option builds a separate physical open on bank 0's VDDARRAY!
by removing its Via4 drops. Run the same audit on the copy and inspect the
failing endpoint.

```sh
openroad -python flow/par/macro_power.py flow/build/par/npu_top_floorplan.odb \
    flow/build/endpoints.json --break-copy flow/build/open-control.odb
openroad -python flow/par/macro_power.py flow/build/open-control.odb \
    flow/build/open-control.json  # exits 1 for the control
```

## Stream-out blocker

At klt `0a912b9a`, the shared DEF-to-GDS merge rejects eight empty leaves
defined and referenced by the IHP SRAM itself. The checkpoint includes
the full NPU floorplan DEF, physical contact checks, tools and input hashes.
Detailed routing, merged-layout verification, routed simulation and timing
remain pending. [Floorplan record](records/20270101T0249Z/record.json) ·
[Upstream issue](https://github.com/2AMLogic/klayout-tools/issues/12389)

Replay the merge before spending time on a new route.

```sh
gzip -dc flow/par/records/20270101T0249Z/npu_top.floorplan.def.gz \
    > flow/build/floorplan/replay.def
klt place-and-route flow/par/place-and-route.json \
    --from-def flow/build/floorplan/replay.def --pdk ihp-sg13g2 \
    --pdk-root flow/build/pdk --format json
```

On a successful replay, check the four macro instances and their hierarchy,
then run the full route and the checks in section 6 of the target specification.
