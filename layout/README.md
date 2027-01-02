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

See [four-bank verification](four-bank.md) for the #15 route, the fill
change and separate results on the filled layout.

## Batch runs

The full-chip decks, extraction and ERC need more memory than a shared
worker provides. [batch.py](batch.py) runs one check per job from the
committed exports. It decompresses the [final GDS](#final-gds), the
filled DEF and the routed Verilog and refuses any hash that differs from
the [implementation record](../flow/par/records/20270102T013622Z/record.json).
It clones the pinned PDK release, verifies the toolchain pin and calls
the same runners as the commands above.
[batch-requirements.txt](batch-requirements.txt) installs the pinned klt
and KLayout Python module. The instance must provide native KLayout.

```sh
python layout/batch.py antenna --timeout-s 6000
```

The first argument is `main`, `density`, `antenna`, `maximal`, `lvs` or
`erc`. Each job writes `flow/build/batch/<check>/` and starts from an
empty `flow/build`. `summary.json` records the tool versions, the staged
hashes, each command with its exit status and run time, and the largest
resident set of any child process. A timeout stops the whole process
group and is recorded as `timeout`.

Submit one check per job with the fleet's `repo-script` submitter. Name
`layout/batch.py` as the script, `layout/batch-requirements.txt` as the
requirements file and `flow/build/batch` as the output. The recorded
runs used 64 GiB instances for the decks. LVS and ERC ran on 64 and
128 GiB and peaked at 6.9 and 10.9 GiB.

The maximal deck can need more than 6,000 s. The default `heavy` profile
ends a job at 7,200 s, so use the `heavylong` profile with a longer
limit in both places. Leave room in the outer limit for setup.

```sh
repo-script-submit.py --source-dir . --script layout/batch.py \
    --requirements layout/batch-requirements.txt --output flow/build/batch \
    --shard "maximal --timeout-s 8400" --image-profile heavylong --timeout 9600 \
    --wait-for-capacity 600 --no-wait
```

Spot can reclaim a job. The submitter's `--collect` keeps waiting then,
so check `state` in the job's `status.json` with `--allow-partial --wait 0`.
The deck cannot be split, so a reclaimed run may use
`--capacity on-demand`.

Archive the collected shards afterwards.

```sh
python layout/receipt.py flow/par/records/<stamp> main=<shard> density=<shard> \
    antenna=<shard> maximal=<shard> lvs=<shard> erc=<shard>
```

[receipt.py](receipt.py) compresses the reports, recomputes each verdict
from the archived report and hashes every file. A new receipt passes a
check only if all of these hold, and lists under `refused` what does not:

- The fleet reports the job as `done`, not partial, with exit code 0. For
  ERC this is the exit code of `batch.py`, which is 0 when it accepts the
  exit code 4 of `klt erc`.
- The job's own summary says it passed on the exports of the implementation
  record.
- Every deck, extraction and ERC report names that record's GDS.
- A deck report covers the category list of its deck. The density job
  has a sparse and a dense run. Both are needed, each with the categories
  and the fired control of its own fixture.
- The LVS report meets the conditions of `lvs.py`, including a layout
  pin for every reference port.

An unfinished job has no report and stays open. A check is archived once
per record. Collect a retry into a new record. A later check can be added
only to a receipt of the same implementation record, and only while every
file in its manifest still has the recorded hash. Collections on one host
run one after the other. Records written before
these conditions keep their verdicts. The batch LVS report of
[20270102T021230Z](../flow/par/records/20270102T021230Z/record.json)
leaves 32 pins reference-only and does not meet them. The promoted
comparison in its `lvs-pins/` meets the LVS condition.

## Area

[area.py](area.py) measures the block outline of the merged GDS. It
requires one outline box equal to the DEF die area, no layout outside
it and four SRAM placements, counting each element of an array. The
reported hashes are of the bytes it measured. Record the area only for
a GDS with clean DRC and matched LVS. It needs the KLayout Python module.

```sh
python layout/area.py flow/build/par/npu_top.gds flow/build/par/npu_top.def -o area.json
```

## DRC

`drc.py` runs the four KLayout decks selected by the PDK's
`run_drc.py --antenna` at the pinned revision. They cover the main tables
(including FEOL, BEOL, angle, off-grid, pin, forbidden and recommended
rules), antenna, density and maximal checks. The native engine keeps
the JSON reports, deck logs and KLayout marker databases under
`flow/build/drc/`. Check the reported rule categories and coverage.
`coverage_unknown` leaves a gap even with zero markers.
On memory-constrained hosts run one deck at a time. Use `--timeout-s`
to adjust the default 6,600 seconds per native KLayout run. The timer
includes shutdown, which can take considerable time while swapping.
An interrupted run may leave a complete marker database without a
successful klt report. Keep that check open.

### Checking native coverage

The [category manifests](categories/) come from running the pinned decks
on **independent empty layouts** with the same switches. The runner
requires exact category names. Missing names and additional names,
including substitutions that preserve the count, fail the check.

| Deck relative to `libs.tech/klayout/tech/drc` | Scope | Categories |
|---|---|---:|
| `ihp-sg13g2.drc` | Main tables, FEOL, BEOL, angle, grid, pin, forbidden, recommended and connectivity | 590 |
| `rule_decks/antenna.drc` | Poly and contact, cumulative metal and via ratios with and without diode protection, diode geometry | 31 |
| `rule_decks/sg13g2_maximal.drc` | Additional device, well, latch-up, material, filler, pad, slit, seal and via checks | 272 |
| `rule_decks/density.drc` | Global limits, local windows and metal slits | 37 across two runs |

In the first three decks the expected output calls run even when they
produce no markers. The main deck additionally tests MIM area and the
edge seal, emitting `MIM.gR` only over the limit and `Seal.l` only with
an interacting seal boundary. This block has no MIM or edge seal.
Review the switches and geometry-dependent branches again if either
the PDK or the design changes. To reproduce the inventories without
reading the layout under test, run from the repository root after the
toolchain check.

```sh
pdk=$PWD/flow/build/pdk
base=$pdk/ihp-sg13g2/libs.tech/klayout/tech/drc
mkdir flow/build/inventory
for name in main antenna maximal; do
    case "$name" in
        main) deck=ihp-sg13g2.drc ;;
        antenna) deck=rule_decks/antenna.drc ;;
        maximal) deck=rule_decks/sg13g2_maximal.drc ;;
    esac
    klt drc --engine klayout --list-rule-categories --format json \
        --pdk ihp-sg13g2 --pdk-root "$pdk" --deck-file "$base/$deck" \
        --deck-var "log=$PWD/flow/build/inventory/$name.log" \
        --deck-var threads=4 --deck-var run_mode=deep --deck-var density=true \
        > "flow/build/inventory/$name.json" || exit 1
    jq -er 'select(.basis=="empty_layout_run") | .rule_categories[]' \
        "flow/build/inventory/$name.json" | cmp "layout/categories/$name.txt" - || exit 1
done
```

Density emits 30 categories **only on violations**. An empty input
cannot establish their execution. The [runner](drc.py) creates two
2 mm square negative controls with no GatPoly and full LBE. For Activ
and all seven metals, one control fills an 820 µm square in a corner,
exercising the lower global limits and both extremes of the 800 µm
windows. The other fills the die to exercise the upper global limits.
The same deck must flag all requested categories on each control before
checking the real layout. Both runs also require the seven unconditional
`Slt.i` categories. Require clean reports under **both** `low/` and `high/`
for the same input hash, with 29 and 23 checked categories respectively
(37 distinct). A failed first run stops the density check. Inspect the
retained database for unexpected categories even if the assertion fails.

### Curated diagnostic

The fifth run uses klt's curated `sg13g2` subset. It cannot certify the
full IHP rule set. The JSON summary counts every hit and shows up to 100 examples.
The per-rule checkpoint in `curated.ndjson` retains all markers. To rerun one deck use `--deck main`, `antenna`,
`density`, `maximal` or `curated` with a fresh `--out` directory.
Never subtract a standalone SRAM result from the routed count.

### Four-bank fill

Use a separate output directory. The scripts require the exact uncompressed
#15 GDS and OpenDB database and refuse to overwrite the originals.
With the [route tools](../flow/par/README.md) on `PATH`, including OpenROAD
with its Python standard library, run these commands from the repository root.

```sh
run=flow/par/records/20270101T143424Z
mkdir -p flow/build/par
for file in npu_top.gds npu_top.def npu_top.v npu_top.spef npu_top_route.odb; do
    gzip -dc "$run/$file.gz" > "flow/build/par/$file" || exit 1
done
python layout/fill.py flow/build/filled
openroad -python layout/fill_odb.py flow/build/filled
python layout/drc.py flow/build/filled/npu_top.gds --deck density --out flow/build/filled/drc
```

The PDK fill macros use `EdgeSeal.holes`. This block has no EdgeSeal.
[fill.py](fill.py) uses the block outline, keeps Activ fill outside
all cells and excludes the complete SRAM boxes from Metal1–3 fill.
On Metal4 and above it excludes the conductors themselves, including
the macro pin shapes. The Metal1 pitch follows the 3.78 µm standard-cell
rows. Metal2 and Metal3 use rectangles clipped around the dense wiring.
The higher levels use regular arrays. All fill uses datatype 22.

The readback check removes only the added fill from an in-memory copy
and compares the resulting hierarchy, geometry and properties with the
original at zero tolerance. [fill_odb.py](fill_odb.py) transfers all seven
metal layers to OpenDB as `FILLS`. Activ has no routing technology layer
in the LEF and remains in the GDS. The script checks each DEF rectangle
against the stream readback and verifies the original DEF hash outside
`FILLS`. Run [check_route.tcl](check_route.tcl)
with the filled database at `flow/build/par/npu_top_route.odb` in a fresh
build to recheck routing and antenna and export matching Verilog and DEF.
Revalidate every gate on that implementation. The §5.2 decision for the
original route does not transfer.

### Final GDS

Two steps follow fill. Neither changes the DEF, the OpenDB database, the
SPEF or the routed Verilog. Every check that reads the GDS must run
again on the result. The [implementation record](../flow/par/records/20270102T013622Z/record.json)
holds the GDS, both step reports and the three hashes of the chain.

```sh
gzip -dc flow/par/records/20270101T191111Z/npu_top.gds.gz > flow/build/par/npu_top.gds
(cd layout && python well_patch.py ../flow/build/par/npu_top.gds ../flow/build/patched)
python layout/macro_stream.py flow/build/patched/npu_top.gds \
    flow/build/pdk/ihp-sg13g2/libs.ref/sg13g2_sram/gds/RM_IHPSG13_2P_1024x32_c2_bm_bist.gds \
    flow/build/stream
```

**NWell at cut row ends.** [well_patch.py](well_patch.py) accepts only
the filled GDS. It reads the `NW.d` markers of the
[complete maximal run](../flow/par/records/20270101T235330Z/record.json)
and pairs the two ends of each cut row. Between each pair it adds one
top-level NWell box that moves both well corners to 0.31 µm from the
n-well tie of the continuing row. It refuses a box that overlaps
existing NWell, leaves a gap along the row, or comes within 1 µm of
Activ, GatPoly, their fill, nBuLay or PWell:block outside the well.
`patch.json` counts NWell to N+Activ separations under 0.31 µm at each
row end before and after. That count uses the KLayout Python module and
is a local measurement. The readback removes the added boxes and
requires the filled layout at zero tolerance.

**SRAM stream records.** KLayout writes the elements of a cell in its
own order. After the merge and two rewrites, 160 of the 175 SRAM
structures held the same elements as the PDK GDS in a different order.
[macro_stream.py](macro_stream.py) copies every SRAM structure verbatim
from the pinned PDK GDS and keeps all other structures as they were. It
works on GDS records and writes no geometry of its own. KLayout then
compares the result with its input at zero tolerance. Run it last. Any
later rewrite through KLayout reorders the records again.

**Why the order matters.** [m2c1.py](m2c1.py) cuts the `M2.c1` rule and
its six layers from the pinned maximal deck and runs it alone in deep
and flat mode. It also measures the Metal2 enclosure of each flagged
Via1 from merged geometry. A single rule is a diagnostic. Only the
complete deck gives a verdict.

```sh
(cd layout && python m2c1.py ../flow/build/m2c1 \
    pdk_sram=../flow/build/pdk/ihp-sg13g2/libs.ref/sg13g2_sram/gds/RM_IHPSG13_2P_1024x32_c2_bm_bist.gds \
    filled_sram=../flow/build/par/npu_top.gds:RM_IHPSG13_2P_1024x32_c2_bm_bist \
    filled=../flow/build/par/npu_top.gds final=../flow/build/stream/npu_top.gds)
```

### Merged layout

This section describes the first route, before #15.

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

`klt extract` looks for the label of a DEF pin under the pin's DEF net
name. The routed Verilog assigns each `wb_dat_o` port from an internal
net, so those 32 DEF pins carry a different net name and extraction
leaves them internal ([klayout-tools#12590](https://github.com/2AMLogic/klayout-tools/issues/12590)).
`lvs.py` promotes them from the layout labels instead. For every DEF pin
that extraction left internal it requires exactly one label with the
pin's name, at the pin's DEF position, on the net that the DEF names
for that pin. It then renames that net to the pin name in the top
subcircuit and adds it to the pin list. Any disagreement stops the run.
`pins.json` lists each promoted pin with both positions and both net
names. The comparison then anchors these pins by name like the others.
The run fails if any reference port is left without a layout pin.

## Supply ERC

`erc.json` declares VDD and VSS from Metal1 through both TopMetal levels.
The `same_net_as` entries require the macro labels to share their intended
grid. In NWell the tap uses Activ excluding pSD. In its complement the
substrate tap uses Activ with pSD. Each requires Cont to Metal1.
The findings-only run checks connections and ties. Antenna checks use
the dedicated native deck above. Without findings klt exits 4 and
reports `status: not_checked`, because no antenna level was graded. Any
finding exits 3. Apply the check below to the report in both cases.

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
