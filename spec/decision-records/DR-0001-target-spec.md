# DR-0001: initial target specification

Status: RATIFIED

Spec: [target-spec.md](../target-spec.md). Issue: #1.
Kind: spec rows and bounds (EE and market review both apply).
Ratification follows the installed
[two-key lane](../../.loom/docs/ratification-lane.md#the-post-merge-veto),
including its 24-hour post-merge operator veto.

## Context

The README holds a draft target table with the slow-corner clock open. #2
(RTL and SRAM wrapper) and #4 (physical signoff) need fixed macro masters,
clock and pass criteria. The design is a port of `2AMLogic/sky130-npu`
(`e4051d4`), whose banks are 1rw1r and whose clock target is 50 MHz. The PDK
reference is IHP-Open-PDK `5cccb161` (`v0.3.0`).

#2 has since merged the wrapper, RTL simulation records and a pre-layout
synthesis and STA record. That STA does not close at the draft 100 MHz (slow
minimum period 31.16 ns, no placement, buffering or wires; target-spec section
5.2). Issue #4 will implement against the 100 MHz target. Clock ratification
awaits extracted timing on the routed block.

## Decision

Adopt [target-spec.md](../target-spec.md): rows marked *set* bind; rows marked
*deferred* do not.

## Departures from the draft

| Row | Draft | Spec | Reason |
|---|---|---|---|
| SRAM port type | single-port (`1P`) macros | one `2P_1024x32` per bank | At `ARRAY_N = 8` upstream reads two words of each active operand bank in the same cycle. One 32-bit 1P macro allows one access, which would double the feed phase (`K` → `2K` cycles) and require changing the pinned RTL. A 64-bit 1P macro would not; see "SRAM choice". |
| Cells and supply | "SG13G2 1P SRAM macros" | the 2P macro | same |
| Requantize | per-tensor/channel | per tile operation (per-tensor) | Upstream RTL applies one `mult` and `shift` to the whole tile. Per-channel is deferred. |
| Convolution | "2-D convolution (`im2col`)" | `im2col` done by the host | Clarification of what upstream implements. |
| Test count | "all 14+ suites" | named upstream modules and cases per level: at `8 × 8`, 27 of 31 block cases at RTL, 23 on netlists | A count alone lets cases drop; the pin fixes the set. Four cases read RTL internals and skip on a netlist, so their checks are RTL-only (target-spec section 2.4). |
| Stretch clock | 150 MHz (6.67 ns) | 110 MHz | The selected macro's slow-corner clock-to-output is 7.30 ns or more, longer than the whole period, and upstream captures read data in the next cycle. 150 MHz is deferred. |
| Target clock | OPEN (draft 100 MHz) | 100 MHz implementation target | Keep the draft value for #4. Ratification awaits routed STA. |
| Fallback clock | 50 MHz | 50 MHz, with an explicit invocation condition | A fallback without a condition can absorb any miss. |
| Physical signoff | "DRC clean (0 antenna, 0 spacing)" | Full-deck DRC, gate-level LVS, per-class ERC tie coverage and routed supply paths to every rail and macro pin | A clean ERC report can cover only the labelled islands and omit an applicable tie class. Macro violations count. |

## SRAM choice

Capacity is met by every option below (16 KB). Area is the sum of LEF outlines,
computed, without halos. Clock-to-output is the slow-corner datasheet value.

| Option | Ports per bank | Macros | Macro area | Clock-to-output | Verdict |
|---|---|---|---|---|---|
| 1 × `1P_1024x32` | 1 | 4 | 0.561 mm² | 7.32 ns | rejected: half the operand bandwidth |
| 1 × `2P_1024x32` | 2 | 4 | 1.057 mm² | 7.48 ns | **chosen** |
| 1 × `1P_512x64` | 1, 64-bit | 4 | 0.600 mm² | 6.48 ns | alternative, see below |
| 2 × `1P_512x32`, split by address parity | 1 + 1 | 8 | 0.638 mm² | 6.45 ns | alternative, see below |
| 2 × `2P_512x32` | 2 + 2 | 8 | 1.205 mm² | 6.62 ns | rejected: more area and macros than chosen |

**Feed bandwidth and the bank contract are separate requirements.** The
`8 × 8` feed needs 8 bytes per operand bank per cycle from an aligned address.
`RM_IHPSG13_1P_512x64_c2_bm_bist` holds 4 KB and returns that whole vector in
one read, with 32-bit host and result writes done through its bit mask. Upstream's
bank interface is more than that: 1rw1r, two ports with independent addresses.
At `8 × 8` upstream already denies the host the active operand banks while
busy, and a wrapper could merge the two aligned word reads into one. At
`4 × 4` the host may write outside the operand range in an active bank while
the array reads it, which one port cannot serve without stall logic. The 64-bit
macro would be about 0.46 mm² smaller and about 1 ns faster than the chosen
one. The 2P macro is retained to keep the upstream 1rw1r contract at both array
sizes with no added arbitration, not because `8 × 8` needs two ports. A
directed Icarus run of the pinned PDK functional model (four masked 32-bit
writes, then two 64-bit reads on consecutive clocks) returned both vectors
correctly; this does not test a wrapper or timing.

The parity split is the other serious alternative: it is about 0.42 mm² smaller and
about 1 ns faster. At `ARRAY_N = 8` operand offsets are multiples of 8 bytes,
so the two words of a vector always fall in different halves. It was not chosen
because it does not implement upstream's bank contract, two independent
addresses per cycle: at `ARRAY_N = 4` the host may write an active bank while
the array reads it, and both can hit one half. That needs stall or arbitration
logic the pinned RTL does not have, plus twice the macro count to place and
power. **Reopen** the choice between all three with a new record if #4 cannot
meet 100 MHz because of the macro read path, or if an area bound is set that
the 2P choice cannot meet.

Other `1P` masters with 32-bit words are `256x32` (needs 16 macros) and
`8192x32_c4` (32 KB, larger than a bank). `2AMLogic/sg13g2-sram` (commit
`ac268711`, `layout/sram_256x32`) was looked at as the other source: it is a
256 × 32 macro, and no view from it is used. The inventory of the chosen master
and its reproduction commands are in target-spec section 3.3. Local PDK 0.3.0
copies of all `sg13g2_sram` files and `sg13g2_stdcell` libraries (233 files)
were checked to have the same git blob hashes as the pinned commit.

Issue #2 built the wrapper and recorded the same master for `ARRAY_N = 8` in
[decision 0001](../decisions/0001-sram-bank-macro.md), which stays `proposed`.
Its `2P_512x32` choice for an `ARRAY_N = 4` build is not a row of this spec.
Changing the `8 × 8` master needs a new record.

## Clock values

- **100 MHz target.** Kept from the draft. The slow-corner macro views exist,
  so it can be checked. The macro read path leaves about 2.3 to 2.7 ns of the
  10 ns period. The only analysis of the `sg13g2_stdcell` paths is the
  pre-layout STA above, which does not close at 10 ns or at the 20 ns fallback
  period. The worst slow setup path in that run is between standard-cell
  registers. Section 5.1 requires #4 to establish closure for the whole block.
- **50 MHz fallback.** The upstream target, so a fallback result still matches
  the sibling block. Conditions: target-spec section 5.2.
- **110 MHz stretch.** Leaves about 1.4 to 1.8 ns after clock-to-output.
  Analytical only.

## Deferred rows

| Row | Reason | Resolved when |
|---|---|---|
| `16 × 16` array (stretch) | Upstream rejects `ARRAY_N = 16` at elaboration; interleaved banks are not designed | upstream implements it and a new record pins that commit |
| 8 banks, 64 KB (stretch) | Only needed by `16 × 16`; no `2P_2048x32` master exists, so it needs a new bank mapping | with the `16 × 16` record, naming masters and count |
| Depthwise separable convolution (stretch) | No tile mapping upstream | a record with golden-model and RTL support |
| Per-channel requantize | Not in pinned RTL | upstream adds it with golden tests and the pin moves by a new record |
| R4 post-synthesis and post-route correctness | Only RTL has a passing block record with the PDK SRAM models | For each level, a new record cites a committed byte-exact run on that netlist with 23 passes and only the eight specified skips (section 2.4). |
| Formal multiplier/requantizer equivalence (stretch) | No formal setup exists here | a record naming the tool, properties and bounds, with a passing run |
| R6 post-route clock | The pre-layout run misses 10 ns. No extracted run exists at 100, 50 or 110 MHz. | A new record cites routed results passing section 5.1 at the frequency claimed. A fallback claim also requires section 5.2. Stretch remains optional. |
| R7 physical signoff | No routed block GDS or signoff reports exist. | A new record cites the same-route DRC, antenna, LVS, ERC and PDN evidence and the broken-macro-connection control in section 6. |
| 150 MHz | Shorter than macro clock-to-output | a record adding a read pipeline stage or faster memory, with post-route slow-corner evidence |
| Area | Draft has no row; nothing is placed | #4 produces a DRC- and LVS-clean area and a record sets the bound |
| Power | Draft has no row; no activity-based estimate exists | a post-route power report on the reference workloads, then a record |
| I/O timing budget, clock uncertainty | No integrating chip or clock source is defined | #4 declares them in its SDC with each result; a record ratifies them when an integrator exists |
| Cold low-voltage and skewed-process corners | No Liberty views in the PDK pin | IHP publishes both cell and SRAM views and the pin moves |

## Consequences

The R7 tie check has a reproducible negative control in the
[pinned KLayout Tools IHP cell fixture](https://github.com/2AMLogic/klayout-tools/blob/377a371962bfb448fdf6ff67c444ed79983102dc/tests/helpers/erc_pnr_cells.py).
Remove the n-well tap contacts and declare only the substrate tie. Both rails
still have one island and `klt erc` reports clean with `missing_tie_checked`
true. The coverage check in section 6 rejects that report. Restoring the
n-well declaration exposes the missing contact. The block-level control in
issue #4 separately breaks a routed SRAM supply connection.

- The #2 wrapper maps each bank to one 2P macro.
- #4 places four 685.49 × 385.37 µm macros and connects `VDD!`, `VDDARRAY!`
  and `VSS!`.
- A buyer should read the GMAC/s figures as peaks: the 32-bit host bus moves
  at most one word every 2 clocks, so end-to-end utilization is at most 12.5 %
  with full operand reload and 25 % with one operand reloaded, before result
  reads and control traffic (target-spec section 3.2). A directed Icarus run of
  the pinned upstream RTL wrote 16 bank words in 32 clocks.
- If #4 cannot run the full DRC rule set through `klt`, physical signoff stays
  open and the gap is filed against klayout-tools.
