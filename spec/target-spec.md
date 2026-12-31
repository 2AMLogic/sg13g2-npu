# sg13g2-npu target specification

Status: RATIFIED

The rows marked **set** in section 1 and the sections that define them are
ratified on merge after independent EE and market reviewers approve this PR's
current head. Neither reviewer may have authored the PR or the design. Each
new push requires both reviews again. Rows marked **deferred** remain open.

Decision record: [DR-0001](decision-records/DR-0001-target-spec.md). It gives
the reason for every departure from the draft table in the README and the
resolution condition for every deferred row.

Each entry is either **set** (binding) or **deferred** (not ratified). Every number below is a requirement, a value read
from a PDK view, or arithmetic on those. **Nothing here is a measured result of
this design**: there is no post-layout frequency, area, throughput or power.
RTL simulation records are in `verification/records/`, and a pre-layout
synthesis and STA record is in `flow/synth/records/` (section 5.2). Neither
evaluates R6, and no netlist level of R4 has been run.

Upstream references are to `2AMLogic/sky130-npu` at commit
`e4051d4d6a6b229302ba4ef0cfe952f460ea547c` ("upstream"). PDK references are to
`IHP-GmbH/IHP-Open-PDK` at commit
`5cccb161f7492697cfa52eb14dc03beb00bdca9e` (tag `v0.3.0`, "PDK pin").

## 1. Rows

| # | Parameter | Target | Fallback | Stretch | State |
|---|---|---|---|---|---|
| R1 | Array | `8 × 8` (64 MACs), output-stationary `INT8 × INT8 → INT32` | none | `16 × 16` (256 MACs) | target set; stretch deferred |
| R2 | On-chip SRAM | 4 banks × 4 KB = 16 KB, one `RM_IHPSG13_2P_1024x32_c2_bm_bist` per bank | none | 8 banks, 64 KB | target set; stretch deferred |
| R3 | Operations | GEMM; 2-D convolution (host `im2col`); INT32 bias add; requantize per tile operation; ReLU | none | depthwise separable convolution | target set; per-channel requantize and stretch deferred |
| R4 | Numerical correctness | bit-exact against the integer golden model, RTL, post-synthesis and post-route | none | formal equivalence of multiplier and requantizer | target set; stretch deferred |
| R5 | Cells and supply | `sg13g2_stdcell` + the R2 macro; 1.2 V ± 10 % (1.08 to 1.32 V); −40 °C to 125 °C | none | none | set |
| R6 | Clock `f_clk`, post-route | 100 MHz | 50 MHz (section 5.2) | 110 MHz | set as requirement; not measured |
| R7 | Physical signoff | section 6 | none | none | set |

Not set by this document, and absent from the draft: area, power, I/O timing
budget and clock uncertainty (DR-0001, "Deferred rows").

## 2. Array, operations and arithmetic

### 2.1 Tile operation

One operation computes, for `0 ≤ m, n < 8` and `1 ≤ K ≤ 256`,

```
acc[m][n] = Σ_{k<K} A[m][k] · B[k][n]        # A, B signed INT8; acc INT32, exact
t[m][n]   = acc[m][n] + bias[n]              # bias INT32 in [-2^30, 2^30)
```

`|acc| ≤ 256 · 128 · 128 = 2^22`, and the bias bound keeps `t` inside INT32.
Bias outside that range is outside the contract.

### 2.2 Requantize and ReLU

`mult` is UINT16, `shift` is 0 to 47, `relu` is a flag. One `(mult, shift,
relu)` applies to all 64 outputs of an operation. Zero point is 0.

```
p = t · mult                                  # exact
r = (p + (1 << (shift-1))) >> shift           # shift > 0; arithmetic shift
r = p                                         # shift == 0
if relu: r = max(r, 0)
out = min(max(r, -128), 127)
```

Ties round toward +infinity (`-1.5 → -1`, `1.5 → 2`).

### 2.3 Convolution and larger matrices

The host lowers 2-D convolution to GEMM by `im2col` (zero padding with value 0)
and splits matrices into `8 × 8` output tiles, zero-padding the edges. The
hardware has no convolution address generator. `K > 256` is unsupported.

### 2.4 Golden model and checks (R4)

The golden model is upstream `verification/golden/`: Python, exact integers, no
floating point, independent of the RTL. Its interface and bank layout are
upstream `spec/npu.md` sections 3 to 6, which also define the host interface
(Wishbone B4 classic slave) and register map that this port keeps.

A passing run compares every output byte exactly. Any mismatch is a failure.
The pinned suite (upstream `verification/`) means these three modules here:

- `tests/test_bitexact.py`: 31 cases on the whole block (27 test functions, two
  of them parametrized), run at all three levels below;
- `tests/test_sram_bank.py`: 1 case on the SRAM bank wrapper alone, RTL only;
- `tests/test_golden.py`: tests of the golden model, with no device under test,
  including the `conv2d_int8 == gemm_int8(im2col(x), …)` property.

| Level | Device under test | SRAM model | `test_bitexact` run / skipped at `ARRAY_N = 8` |
|---|---|---|---|
| RTL | pinned RTL + SG13G2 bank wrapper | PDK Verilog of the R2 macro | 27 / 4 |
| Post-synthesis | Yosys netlist on `sg13g2_stdcell`, run with `--netlist` | same | 23 / 8 |
| Post-route | routed netlist, run with `--netlist` | same | 23 / 8 |

The only permitted skips are:

| Case | Skipped at | Reason |
|---|---|---|
| `test_shared_bank_boundary` (4 parametrized cases) | all levels | applies to `ARRAY_N = 4` only |
| `test_done_set_beats_status_w1c` | post-synthesis, post-route | reads `done_set`, `u_host.reg_wr` and controller state in the RTL hierarchy |
| `test_soft_reset_beats_done_set` | post-synthesis, post-route | same kind of internal access (`done_set`, `soft_reset`) |
| `test_start_beats_done_set` | post-synthesis, post-route | same kind of internal access (`done_set`, `start`) |
| `test_requant_latency_matches_req_lat` | post-synthesis, post-route | reads `u_ctrl.REQ_LAT` and the requantizer valid signals |

All four netlist-only skips must run and pass at RTL. The behavior they
check (same-cycle STATUS precedence and the drain/requantizer latency match) is
**not** verified on either netlist by this suite; every post-synthesis and
post-route result states that. Any other skip, any case that does not run, any
failure and any byte mismatch fails the level. The SRAM Verilog models are
functional, so gate-level simulation says nothing about timing; section 5 does.

## 3. SRAM

### 3.1 Masters

| Item | Value |
|---|---|
| Master | `RM_IHPSG13_2P_1024x32_c2_bm_bist` |
| Ports | 2 (A and B), each read/write, synchronous, 32-bit bit mask |
| Depth × width | 1024 words × 32 bits |
| Count per logical bank | 1 |
| Banks | 4 (banks 0, 1: A ping-pong; banks 2, 3: B ping-pong) |
| Footprint (LEF `SIZE`) | 685.49 × 385.37 µm (0.264 mm²) |
| Supply pins | `VDD!`, `VDDARRAY!` (both on VDD), `VSS!` |

Capacity: `4 banks × 1024 words × 32 bits = 131072 bits = 16384 bytes`
= 4 banks × 4 KB. The four macros alone occupy `4 × 264167 µm² ≈ 1.06 mm²`
(LEF outlines, no halo, not a block area).

The wrapper presents upstream's 1rw1r bank contract: port A is the read/write
port, port B is read-only (write enable tied off), the 4-bit byte mask is
replicated to the 32-bit bit mask, both `*_DLY` pins are tied to 1 and BIST is
tied off. A read and a write of one word in one cycle on different ports has no
defined result and the design does not use it.

### 3.2 Port bandwidth at `ARRAY_N = 8`

Per cycle while operands stream (`FEED`):

| Access | Words needed | Where | Ports available there | Ports used |
|---|---|---|---|---|
| A operand read (8 bytes) | 2 | active A bank | 2 | 2 |
| B operand read (8 bytes) | 2 | active B bank | 2 | 2 |
| Result write | 0 | (writes happen after `FEED`) | none | 0 |

While results drain: 1 result word per cycle, 16 words per tile, on the
read/write port of the output bank; operand reads are 0.

Limits that follow (derived from upstream RTL, to be confirmed by simulation):

- One operation takes `K + 35` busy cycles (`K` feed, 16 skew flush, 16 drain,
  3 requantize). Drain does not overlap the next operation, so peak array
  utilization is `K / (K + 35)`: 88 % at `K = 256`, 65 % at `K = 64`.
- At 100 MHz the peak rate is 6.4 GMAC/s and one operation at `K = 256` is at
  most 5.6 GMAC/s. At 50 MHz these are 3.2 and 2.8.
- The host cannot access the active A or B bank while the block is busy. It
  fills the other ping-pong bank.
- The host bus is 32 bits, and the upstream Wishbone slave ignores a new
  request while its registered ACK is high, so sustained transfers move at most
  one word every 2 clocks.
- Reloading both operand tiles takes `4K` words, so at least `8K` clocks.
  Loading the other ping-pong bank can overlap compute, so in steady state one
  operation takes at least `max(8K, K + 35)` clocks. With full reload for every
  operation, end-to-end utilization is therefore at most **12.5 %**, whatever
  the array does. With one operand resident and one reloaded (`2K` words, at
  least `4K` clocks) it is at most **25 %**. Result reads and control traffic
  are not counted and can only lower both. At 100 MHz these bounds are 0.8 and
  1.6 GMAC/s.

### 3.3 View inventory

All paths are under `ihp-sg13g2/libs.ref/` at the PDK pin. "Blob" is the first
12 hex digits of the git blob hash.

| View | Path | Blob |
|---|---|---|
| LEF | `sg13g2_sram/lef/RM_IHPSG13_2P_1024x32_c2_bm_bist.lef` | `62442b894b7c` |
| GDS | `sg13g2_sram/gds/RM_IHPSG13_2P_1024x32_c2_bm_bist.gds` | `03f216c3b304` |
| CDL | `sg13g2_sram/cdl/RM_IHPSG13_2P_1024x32_c2_bm_bist.cdl` | `2c356c95a438` |
| Verilog | `sg13g2_sram/verilog/RM_IHPSG13_2P_1024x32_c2_bm_bist.v` | `5d3aba84fd00` |
| Verilog core | `sg13g2_sram/verilog/RM_IHPSG13_2P_core_behavioral_bm_bist_ideal.v` | `2f374f74df32` |
| Datasheet | `sg13g2_sram/doc/RM_IHPSG13_2P_1024x32_c2_bm_bist.txt` | `bc31661a5077` |

Liberty by corner, beside the matching standard-cell library:

| Corner | Process / V / T | SRAM `sg13g2_sram/lib/…` (blob) | Cells `sg13g2_stdcell/lib/…` (blob) |
|---|---|---|---|
| slow | slow, 1.08 V, 125 °C | `…_slow_1p08V_125C.lib` (`88af471446a9`) | `sg13g2_stdcell_slow_1p08V_125C.lib` (`a8077d89a51e`) |
| typ | typ, 1.20 V, 25 °C | `…_typ_1p20V_25C.lib` (`541d09d8b815`) | `sg13g2_stdcell_typ_1p20V_25C.lib` (`6768e90d97ea`) |
| fast | fast, 1.32 V, **SRAM −55 °C, cells −40 °C** | `…_fast_1p32V_m55C.lib` (`c0e5411d5971`) | `sg13g2_stdcell_fast_1p32V_m40C.lib` (`55b7f7792f70`) |

No selected-master view is missing at these three corners. **Missing from both
libraries:** any low-voltage cold view (1.08 V, −40 °C) and any skewed-process
view. The fast pairing's temperatures do not match; both facts are reported
with every timing result.

Reproduce the inventory:

```bash
git clone --filter=blob:none --no-checkout --depth 1 --branch v0.3.0 \
  https://github.com/IHP-GmbH/IHP-Open-PDK
cd IHP-Open-PDK
git rev-parse HEAD   # 5cccb161f7492697cfa52eb14dc03beb00bdca9e
git ls-tree -r HEAD ihp-sg13g2/libs.ref/sg13g2_sram | grep RM_IHPSG13_2P_1024x32
git ls-tree -r HEAD ihp-sg13g2/libs.ref/sg13g2_sram | grep RM_IHPSG13_2P_core_behavioral_bm_bist_ideal
git ls-tree -r HEAD ihp-sg13g2/libs.ref/sg13g2_stdcell/lib
```

No other source supplies a view. Other candidates are listed in DR-0001.

## 4. Operating envelope (R5)

| Quantity | Min | Nom | Max |
|---|---|---|---|
| Supply `VDD` = `VDDARRAY` | 1.08 V | 1.20 V | 1.32 V |
| Junction temperature | −40 °C | 25 °C | 125 °C |

The macro datasheet allows 1.08 to 1.32 V and −55 to 125 °C, which covers this.
Standard cells are `sg13g2_stdcell` at the PDK pin.

## 5. Clock and timing (R6)

### 5.1 Pass rule

A frequency is **met** only if, on the routed netlist with extracted
parasitics, at that period:

1. At each of the slow, typ and fast pairings in section 3.3, timing uses
   propagated clocks through the implemented clock tree with its extracted
   parasitics. Propagation reaches every active register clock pin and both
   clock pins (`A_CLK` and `B_CLK`) on each SRAM bank.
2. At each pairing, setup and hold both close (worst slack ≥ 0, total negative
   slack 0).
3. At each pairing, there are zero violations of the applicable Liberty limits
   on maximum slew, capacitance and fanout. Every active clock pin passes all
   applicable minimum pulse-width checks, including the 0.4 ns minimum on
   both SRAM clock pins (`A_CLK` and `B_CLK`) at the slow corner.
4. All register and macro timing endpoints are constrained. Each false or
   multicycle path is listed with its justification.
5. For every pairing, each result reports setup, hold and electrical checks
   and includes expanded clock paths or a clock-latency and sink-coverage
   report showing propagation to every clock pin in point 1. Each result
   records the library blobs, parasitic source, SDC (including clock
   uncertainty and I/O delays) and tool versions.

A result with ideal clock timing at any pairing or missing propagation
evidence for any required clock pin leaves R6 unverified.

The **post-route slow corner** is slow process, 1.08 V, 125 °C, with the
slow Liberty of both the standard cells and the SRAM. It decides setup. If the
slow SRAM Liberty view is missing or not loaded, that is a **signoff gap**: the
result is reported as unverified and no closure is claimed at any frequency. A
typ-only result never satisfies this row.

### 5.2 Frequencies

| Level | `f_clk` | Period | Meaning |
|---|---|---|---|
| Target | 100 MHz | 10 ns | the signoff requirement |
| Fallback | 50 MHz | 20 ns | used only under the condition below |
| Stretch | 110 MHz | 9.09 ns | reported if met; never required |

All three are **proposed requirements, not measurements**. For scale, the macro
slow-corner Liberty gives a clock-to-output of 7.30 to 7.71 ns across its
slew and load table, leaving about 2.3 to 2.7 ns at 100 MHz for the bank
multiplexer, capture setup and clock skew.

A pre-layout STA of the synthesized netlist
(`flow/synth/records/20261230T170515Z-72b089f4`, 10 ns ideal clock) does **not**
close: the minimum period is 31.16 ns at slow, 20.44 ns at typ and 13.89 ns at
fast, and hold slack is negative at all three. That netlist is unplaced and
unbuffered with no wires, so these are neither a prediction of the post-route
clock nor a run under section 5.1. They do show that 100 MHz has not been
demonstrated.

**Fallback condition.** 50 MHz becomes the signoff clock only when all hold:
(a) a committed post-route run at 100 MHz fails the pass rule; (b) its failing
checks and affected paths, nets or pins are recorded; (c) at least one further
recorded implementation attempt (synthesis, floorplan or place-and-route
settings, with no change to the pinned RTL or to this row) still fails; and
(d) a new decision record under `spec/` citing those runs is ratified. A 50 MHz
result without that record is reported as "target not met".

## 6. Physical signoff (R7)

All of the following, on one committed layout with macro GDS merged:

| Check | Pass criterion |
|---|---|
| Routing DRC | zero violations, including spacing |
| Antenna | zero violations |
| Layout DRC | zero violations from `klt drc` against the IHP PDK SG13G2 rule set, antenna included. Each result names the deck run. Rules that were not run are a gap, not a pass. A clean curated subset alone does not satisfy this row. |
| Gate-level LVS | `klt lvs` with a gate-level Verilog reference: `status: match` **and** `power_connectivity.status: match`, including every macro signal pin and `VDD!`, `VDDARRAY!`, `VSS!`. An `unmeasured` power check is not a pass. |
| ERC | `klt erc` clean with `VDD` and `VSS` declared as supplies over every strap layer: one connected island per supply and zero `missing_tie` |

Violations inside IHP macro geometry count. Each is listed with attribution;
waiving one needs its own decision record.
