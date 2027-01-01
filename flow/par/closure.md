# Four-bank route for #16

**100 MHz target not met.** The detailed route passes the routing,
antenna and supply checks below. At 100 MHz the slow-corner SRAM read
path misses setup by 2.038569 ns. At 50 MHz the same route passes
[§5.1](../../spec/target-spec.md#51-pass-rule) in every view.
[DR-0002](../../spec/decision-records/DR-0002-routed-clock.md) sets the
§5.2 fallback for this route and keeps the four dual-port macros.

[Manifest](records/20270101T143424Z/record.json) ·
[Request](records/20270101T143424Z/closure.json) ·
[P&R response](records/20270101T143424Z/par-response.json.gz) ·
[DEF](records/20270101T143424Z/npu_top.def.gz) ·
[Merged GDS](records/20270101T143424Z/npu_top.gds.gz) ·
[Verilog](records/20270101T143424Z/npu_top.v.gz) ·
[SPEF](records/20270101T143424Z/npu_top.spef.gz) ·
[OpenDB](records/20270101T143424Z/npu_top_route.odb.gz)

The [hierarchy check](records/20270101T143424Z/hierarchy.json) found
the four transformed SRAM instances and the same 174 descendant cells
as the pinned layout, including the library's eight empty leaves. Use
this GDS and matching Verilog for full IHP layout DRC, LVS, ERC and
measured area in #16. No physical signoff or area is claimed. #4 remains
open.

## Routing and power

- The [route log](records/20270101T143424Z/stages/route.log.gz) accounts
  for all 63,186 multi-terminal signal nets with zero unrouted. Repair
  added 107 diodes after the first pass found 55 affected nets and 68
  pins. The final [DRC report](records/20270101T143424Z/npu_top_route_drc.rpt.gz)
  is empty. The [metrics](records/20270101T143424Z/npu_top_route_metrics.json.gz)
  record 1,448 → 276 → 208 → 1 → 0 markers and zero final errors.
  The [antenna report](records/20270101T143424Z/npu_top_route_antenna.rpt.gz)
  is empty, with zero violating entries, nets or pins.
  OpenROAD warns that it skips `LEF58_ENCLOSURE` rules without a
  `CUTCLASS` (DRT-0349 on Cont, Via1–4 and TopVia1–2). Zero router
  markers cover only the rules the router checks. #16 needs the full deck.
- [gds_power.py](gds_power.py) extracts the two terminal-connected supply
  islands from seven metals and six via layers in the merged hierarchy.
  It includes via pads and cell metal and tests contact with each
  unmerged top-level wire. Labels locate the terminals. Net properties
  identify wires and must cover exactly the DEF inventory. The
  [result](records/20270101T143424Z/gds-power.json) covers 472,097 shapes
  and 63,966 signal names including stubs. No signal touches either supply.
  The [original layout control](records/20270101T143424Z/negative.json)
  detects all five known shorted signals without using router markers.
- The [grid report](records/20270101T143424Z/power/endpoints.json)
  tracks both TopMetal2 block terminals through TopMetal1, Metal5,
  Metal4 and the via stacks to 438 VDD and 439 VSS Metal1 row rails.
  Both [VDD](records/20270101T143424Z/power/intact-VDD.log.gz) and
  [VSS](records/20270101T143424Z/power/intact-VSS.log.gz) pass OpenROAD
  grid connectivity. The independent OpenDB check reaches every Metal4
  figure with zero crossings. Each cell below counts reached/total figures.

| Bank | VDD → `VDD!` | VDD → `VDDARRAY!` | VSS → `VSS!` |
|---|---:|---:|---:|
| 0 | 40/40 | 32/32 | 40/40 |
| 1 | 40/40 | 32/32 | 40/40 |
| 2 | 40/40 | 32/32 | 40/40 |
| 3 | 40/40 | 32/32 | 40/40 |

Removing 288 Via4 contacts on a copy isolates only bank 0's `VDDARRAY!`.
The [OpenDB check](records/20270101T143424Z/power/open.json) reaches
0/32 figures there. [OpenROAD](records/20270101T143424Z/power/open-VDD.log.gz)
names the same instance and pin. VSS stays connected. Both the
[intact](records/20270101T143424Z/power/intact-bindings.log.gz) and
[faulty](records/20270101T143424Z/power/open-bindings.log.gz) logical
binding checks report zero opens and zero crossings.

The [request](records/20270101T143424Z/closure.json) requires connected
supplies. The [completed response](records/20270101T143424Z/par-response.json.gz)
has `status: ok`, `power.pdn: true` and zero unconnected or crossed
supplies. klt reports macro power geometry as `unmeasured` because its LEF
reader could not resolve the pin shapes. The grid and figure checks above
provide the independent physical measurements.

klt's stream audit completed in 435.3 seconds. It checked 62,525 routed
signal nets with zero opens. It reports `unchecked` overall because it
could not identify 1,440 SRAM terminals on 1,439 more nets, 360 per bank.
It skips the whole net in that case, including terminals it did locate.
The [supplemental check](records/20270101T154353Z/gds-power.json) therefore
probes **all 2,883 DEF terminals** of those nets. It transforms the pin
text in each merged cell by the DEF placement and normalizes bus labels
such as `A_DIN<9>` to `A_DIN[9]`. Every terminal is on the same extracted
conductor as its named wires. The 63,964 routed names in klt's audit include
single-pin stubs. The DEF also includes the two unused low address bits.

The [open control](records/20270101T154353Z/open.json) deletes the Via1 at
DEF `(691680, 451500)` in memory. Only `sram_buf_24277/A`, the far end of
`sram_net_24277`, is reported as disconnected. The [first version of this
check](records/20270101T143424Z/gds-power.json) probed only the SRAM pins
and passed that same fault. The [new record](records/20270101T154353Z/record.json)
supersedes its `sram_access` result. The layout is unchanged.

## Extracted timing

[10 ns SDC](records/20270101T143424Z/timing/npu_top.sdc) ·
[20 ns SDC](records/20270101T143424Z/timing-50/npu_top.sdc) ·
[100 MHz summary](records/20270101T143424Z/timing/summary.json) ·
[50 MHz summary](records/20270101T143424Z/timing-50/summary.json)

OpenRCX extracted the final routed database once using the PDK's
`IHP_rcx_patterns.rules`, nominal model 0. Each independent OpenSTA
session reads the same SPEF. The only two unannotated drivers are
`wb_adr_i[0]` and `wb_adr_i[1]`, the unused byte address bits with no
receivers. No driver is partially annotated. The SDCs differ only in
period. Both use 2 ns input and output delays for setup and hold, zero
clock uncertainty, propagated clocks and no false or multicycle paths.
No timing derate, output load or input transition is set.

Each link below opens a full timing report. Slack and TNS are in ns.
The electrical column counts slew, capacitance, fanout and pulse-width
violations in that order.

| Period | Pair | Setup slack | Setup TNS | Hold slack | Hold TNS | Electrical |
|---|---|---:|---:|---:|---:|---|
| 10 ns | [Slow](records/20270101T143424Z/timing/slow.log.gz) | −2.038569 | −59.773026 | +0.037329 | 0 | 0 / 0 / 0 / 0 |
| 10 ns | [Typical](records/20270101T143424Z/timing/typ.log.gz) | +1.867863 | 0 | +0.099349 | 0 | 0 / 0 / 0 / 0 |
| 10 ns | [Fast](records/20270101T143424Z/timing/fast.log.gz) | +4.077963 | 0 | +0.055160 | 0 | 0 / 0 / 0 / 0 |
| 20 ns | [Slow](records/20270101T143424Z/timing-50/slow.log.gz) | +7.961431 | 0 | +0.037329 | 0 | 0 / 0 / 0 / 0 |
| 20 ns | [Typical](records/20270101T143424Z/timing-50/typ.log.gz) | +11.867864 | 0 | +0.099349 | 0 | 0 / 0 / 0 / 0 |
| 20 ns | [Fast](records/20270101T143424Z/timing-50/fast.log.gz) | +14.077963 | 0 | +0.055160 | 0 | 0 / 0 / 0 / 0 |

Slow limits setup at both frequencies. The 32 slow 10 ns failures are
`wb_dat_o[31:0]`. Bank 3's `A_DOUT[28]` reaches `wb_dat_o[28]` at
10.038569 ns against an 8 ns deadline. The worst slow internal setup
path, `_096335_/Q` to `_098659_/D`, passes by 0.397039 ns. Typical
setup is limited by the same output as slow. Fast is limited by bank 3
bit 13 to `wb_dat_o[13]`. The worst hold paths are `_098651_/Q` to
bank 3 `A_DIN[14]` at slow and typical and `_100283_/Q` to
`_100291_/D` at fast.

[sta.tcl](sta.tcl) checks constraints and 10,166 register and macro data
pins per view. [timing.py](timing.py) checks propagated rising and falling
arrivals at all 4,467 flop clock pins and all eight SRAM `A_CLK` and
`B_CLK` pins. Each report contains 4,475 high and 4,467 low pulse checks.
The shortest slow 10 ns SRAM high pulse is 5.060876 ns against the
0.4 ns minimum. The [library pairs and blob IDs](../../spec/target-spec.md#33-view-inventory)
are also pinned by full Git blob ID and SHA-256 in the run manifest.

| Pair | Voltage | Cell temperature and blob | SRAM temperature and blob |
|---|---|---|---|
| Slow | 1.08 V | 125 °C · `a8077d89a51e` | 125 °C · `88af471446a9` |
| Typical | 1.20 V | 25 °C · `6768e90d97ea` | 25 °C · `541d09d8b815` |
| Fast | 1.32 V | −40 °C · `55b7f7792f70` | −55 °C · `c0e5411d5971` |

The fast pair has different temperatures. Both libraries lack a
low-voltage cold view and skewed-process views. The
[klt route estimates](records/20270101T143424Z/npu_top_route.commit.json.gz)
use global routing parasitics. They include 119 hold violations and
379 transitions over the 0.4 ns optimization limit. The extracted
reports above use the applicable Liberty limits per §5.1.

## Functional checks

The [post-synthesis](records/20270101T143424Z/post-synthesis/summary.json)
and [post-route](records/20270101T143424Z/simulation/summary.json)
summaries list every executed and skipped case. Each level has 23 unique
byte-exact passes, zero failures and the eight skips allowed in
[§2.4](../../spec/target-spec.md#24-golden-model-and-checks-r4).
[simulate.py](simulate.py) runs `verification/runner.py --netlist`
against `test_bitexact` using the SG13G2 functional SRAM models. It checks
every shard against the same source hashes, including the Verilog being
tested. The [archive tests](test_closure.py) recompute the summaries,
expand the suite's parameters independently and compare both compressed
exports after decompression to the simulation inputs.

| Skipped cases | Reason |
|---|---|
| `test_shared_bank_boundary/shared=A/side=below`, `test_shared_bank_boundary/shared=A/side=above`, `test_shared_bank_boundary/shared=B/side=below`, `test_shared_bank_boundary/shared=B/side=above` | Only the 4×4 configuration shares these banks. |
| `test_done_set_beats_status_w1c` | Reads internal `done_set`, controller state and `u_host.reg_wr`. |
| `test_soft_reset_beats_done_set` | Needs internal `soft_reset` and `done_set`. |
| `test_start_beats_done_set` | Needs internal `start` and `done_set`. |
| `test_requant_latency_matches_req_lat` | Reads `u_ctrl.REQ_LAT` and requantizer valid signals. |

Both netlist replays leave the three same-cycle STATUS precedence behaviors
and the drain/requantizer latency match **unverified**. The
[prior RTL run](../../verification/records/20261230T180030Z-76462814/record.json)
and [fresh RTL receipt with executed names](../../verification/records/20270101T130043Z-6dc539de/record.json)
pass 27 of 31, including those four cases.

## Attempts before this handoff

- The [original route](records/20270101T083330Z/record.json) has 762 DRC markers,
  five distinct supply shorts, 182 antenna-affected nets, and extracted
  setup, slew and capacitance failures.
- After remapping and buffering the SRAMs, the
  [first repair checkpoint](records/20270101T143424Z/failed/summary.json)
  had 19 fanout failures in every view. The
  [slow report](records/20270101T143424Z/failed/slow.log.gz) shows
  `place21276/X` driving 14 loads against a limit of eight. Seven of
  those loads were antenna diodes. That run was stopped during the next
  repair. It produced no final export.
- The next run introduced fanout repair. Its
  [first detailed pass](records/20270101T143424Z/pass0/stdout.log.gz)
  reached zero markers, then OpenROAD reported EST-0104 during the first
  post-route buffer edit. Five checkpoint resumes failed on local guides
  (DRT-0218 or DRT-0155). The [manifest](records/20270101T143424Z/record.json)
  links each log and the corresponding generated Tcl. A restart from
  the clock tree was stopped when a separate trial resolved the guide
  errors. One further retry using a geometric filter still missed the
  affected nets. The final run resumes the saved pass 0 database with klt's
  original checkpoint record. The intermediate empty DRC file was
  unavailable after the restart. The final report comes from a new
  detailed route after repair.

## Implementation and reproduction

Use the [tool setup](README.md#reproduce-the-distributed-tie-route) through
the offline tests, starting from an empty `flow/build`. Use the following
commands for this build. The [record](records/20270101T143424Z/record.json)
also gives the jq transformation from `place-and-route.json`, exact tool
revisions, PDK view hashes, inputs, compressed and raw file digests.
Run all commands from the repository root.

```sh
export TERM=xterm
run=flow/par/records/20270101T143424Z
python flow/synth/run.py --distribute-ties --booth-map
python flow/par/floorplan.py
cp "$run"/cts.json "$run"/closure.json flow/build/
jq -r '.input_sha256 | to_entries[] |
  select(.key == "flow/build/synth/npu_top.v" or .key == "flow/build/floorplan/rows.def") |
  "\(.value)  \(.key)"' "$run"/record.json | sha256sum --check
klt place-and-route flow/build/cts.json --pdk ihp-sg13g2 \
    --pdk-root flow/build/pdk --format json > flow/build/cts-response.json
```

Choose one way to obtain pass 0 before continuing.

1. **Fresh checkout.** Generate a local checkpoint from the clock tree.
   If routing finishes, proceed to the independent checks. If OpenROAD
   reports EST-0104 after completing pass 0, retain the local database,
   record and log. Continue with the resume command below. Investigate
   any other error before continuing, including DRT-0218 on resume. The
   archived net names do not apply to a new checkpoint.

```sh
python flow/par/route.py place-and-route flow/build/closure.json --resume \
    --pdk ihp-sg13g2 --pdk-root flow/build/pdk \
    --format json > flow/build/par-response.json 2> flow/build/first-route.log
```

2. **Archived checkpoint.** Use this option only when the checkout has
   the original absolute path (for example, mounted there in a container).
   The pinned klt hashes the earlier stages' Tcl, including absolute paths.
   The first command checks the root before copying any files.

```sh
test "$PWD" = "$(gzip -dc "$run"/pass0/npu_top_route_checkpoints.json.gz |
    jq -r '.checkpoints[0].odb_path | split("/flow/build/par/")[0]')"
gzip -dc "$run"/pass0/npu_top_route_pass_0.odb.gz > flow/build/par/npu_top_route_pass_0.odb
gzip -dc "$run"/pass0/npu_top_route_checkpoints.json.gz > flow/build/par/npu_top_route_checkpoints.json
jq -r '.input_sha256["flow/build/pass0/route.odb"] + "  flow/build/par/npu_top_route_pass_0.odb"' \
    "$run"/record.json | sha256sum --check
```

Resume after pass 0 with the matching database and checkpoint record.
klt validates the inputs against the request and prior stages.

```sh
python flow/par/route.py place-and-route flow/build/closure.json --resume \
    --route-checkpoint 0 --pdk ihp-sg13g2 --pdk-root flow/build/pdk \
    --format json > flow/build/par-response.json
```

Recheck all exports and measurements on any new route.

The [synthesis run](../synth/records/20270101T123931Z-5aa2d176/record.json)
maps the same eight RTL files and four dual-port SRAMs at `ARRAY_N=8`.
The dirty flag records local changes during the run. Compare the source
hashes with the [first route](records/20270101T083330Z/record.json).
The Booth and direct slow-library mapping reduces the standard-cell
count from 67,124 to 55,296. Pre-layout STA still fails with ideal clocks.
The [placement and keepouts](README.md#four-bank-npu-place-and-route)
are unchanged. The request uses 16 threads, seed 1, placement density 0.53,
0.3 ns setup and 0.07 ns hold repair margins, and 0.4 ns transition for
optimization. Global routing reserves 30% on Metal2 and 15% on Metal3
and prioritizes the most critical 5% of nets.

[route.py](route.py) extends the pinned klt route stage before klt hashes
the script. It requires the expected insertion points. Compare the
[initial Tcl](records/20270101T143424Z/pass0/pnr_npu_top_route.tcl.gz)
and [resume Tcl](records/20270101T143424Z/stages/pnr_npu_top_route.tcl.gz)
when updating klt. Before global routing, [sram_buffers.tcl](sram_buffers.tcl)
isolates long SRAM branches, legalizes placement and reconnects supplies.
After global routing, diode insertion uses the guides and a 45% ratio margin.
Detailed routing runs without the old three-iteration limit. klt allows seven
rounds of antenna repair and rerouting. Every diode counts as one load.
After each repair, [diode_fanout.tcl](diode_fanout.tcl) splits overloaded
nets at a buffer, grouping the farthest logic sink with nearby loads.
Global routing updates the affected guides. OpenROAD then reruns pin access
and detailed routing. The [stage log](records/20270101T143424Z/stages/route.log.gz)
preserves intermediate failures.

The guide repair applies only to the archived pass 0 database, identified by
SHA-256, and only to its first repair pass. The wrapper reads the 42 net names
from that database's [DRT-0218 diagnostic](records/20270101T143424Z/guide-failure/stdout.log.gz).
[local_guides.tcl](local_guides.tcl) replaces those guides with a region
extending one bin farther on each side on Metal2 and Metal3. It stops
before changing any guide unless each net occupies one bin and all its pins
fit in the new region. The recorded run used an earlier wrapper that repeated
the repair in all seven passes and had no such check. Only its first pass ran.
A [replay of that pass](records/20270101T154353Z/record.json) up to the guides
confirms that both versions produce identical guides for all 42 nets. Fresh
checkpoints get no guide repair.

### Independent checks

Run each command separately and inspect its exit status. Both simulations
use the [zero-delay PDK models and four disjoint case groups](README.md#check-the-implementation).

```sh
python flow/par/gds_power.py flow/build/par/npu_top.def flow/build/par/npu_top.gds \
    --pins flow/build/par-response.json
flow/par/power.sh
openroad -no_init -exit flow/par/records/20270101T085543Z/intact-bindings.tcl
openroad -no_init -exit flow/par/records/20270101T085543Z/open-bindings.tcl
python flow/par/simulate.py flow/build/synth/npu_top.v
python flow/par/simulate.py flow/build/par/npu_top.v
python flow/par/timing.py --also-50mhz
```

The timing command writes both sweeps and exits 1 for a 100 MHz miss.
For a geometry control, substitute the first route's compressed DEF and
GDS below. The expected exit is 1 with the five known shorted signals.

```sh
old=flow/par/records/20270101T083330Z
python flow/par/gds_power.py "$old"/npu_top.def.gz "$old"/npu_top.gds.gz
```

For offline verification, run `python3 -m unittest discover -s flow/par -v`.
With the pinned KLayout Python package, check the compressed exports
directly from any checkout and compare the result with the archived one.

```sh
run=flow/par/records/20270101T143424Z
check=flow/par/records/20270101T154353Z
python flow/par/gds_power.py "$run"/npu_top.def.gz "$run"/npu_top.gds.gz \
    --pins "$run"/par-response.json.gz | cmp "$check"/gds-power.json -
python flow/par/gds_power.py "$run"/npu_top.def.gz "$run"/npu_top.gds.gz \
    --pins "$run"/par-response.json.gz \
    --remove-via VIA_Via1_XY 691680 451500 | cmp "$check"/open.json -
```

The second command is the open control. Its probe exits 1.

To repeat the power and timing checks without rerouting, use the recorded
OpenROAD build, Python 3.10 standard library for its embedded interpreter
and full PDK in a fresh build. Load the exact database used by OpenRCX
and the grid checks.

```sh
run=flow/par/records/20270101T143424Z
mkdir flow/build/par
gzip -dc "$run"/npu_top_route.odb.gz > flow/build/par/npu_top_route.odb
flow/par/power.sh
python flow/par/timing.py --also-50mhz
```
