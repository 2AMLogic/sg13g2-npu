# DR-0004 – Clock for the four-bank signoff layout

Status: RATIFIED for the R6 50 MHz fallback on GDS `1970250d645c…` only

Spec: [§5.2](../target-spec.md#52-frequencies) and row R6. Issue: #16.
Kind: spec row (EE and market review both apply). As with
[DR-0002](DR-0002-routed-clock.md), this status takes effect on merge, after
independent EE and market reviewers approve the PR's current head. Neither
may have authored the PR or the design. A new push requires both reviews
again. The [24-hour operator veto](../../.loom/docs/ratification-lane.md#the-post-merge-veto)
applies.

## Decision

1. **Report "100 MHz target not met".** Keep that statement beside every
   50 MHz claim.
2. Use the 50 MHz fallback in [§5.2](../target-spec.md#52-frequencies) as
   the signoff clock for the [current implementation](../../flow/par/records/20270102T013622Z/record.json),
   GDS SHA-256 `1970250d645c2ebc6892d0a93f1e764e3e05e5e4ec8c45dac0c4c6a372067cd5`.
3. Keep the four `RM_IHPSG13_2P_1024x32_c2_bm_bist` macros, the pinned RTL
   and the interface.

This record replaces [DR-0003](DR-0003-filled-clock.md), which was never
ratified and names an earlier GDS. [DR-0002](DR-0002-routed-clock.md) still
covers only the unfilled #15 route. The 100 MHz target, §5.1 and the 110 MHz
stretch are unchanged. This record grants no layout waiver and no R7 signoff.
Another physical change needs another evaluation.

The IHP maximal deck has no report on this GDS yet. If its result forces a
layout change, this decision ends with this GDS.

## Why the filled timing applies to this GDS

The [STA runs](../../flow/par/records/20270101T191111Z/record.json) used the
filled implementation. They read its database, extract the SPEF from it and
never read the GDS. The current implementation has the same database, SPEF,
DEF and routed Verilog, byte for byte:

| Export | Filled record and current record |
|---|---|
| `npu_top_route.odb` | `ffbc63949271cf30d5a44611f7bb9c44f8516ddcab19c59df672077ac4b35369` |
| `npu_top.spef` | `971847e5165c1f32a5703e1411f8a2d13bc159fa54c71112287bced4bdd639bf` |
| `npu_top.def` | `95bf6456ce89b1e2d286f4e2daa863756f2e2ca29157fa9571629b5f5bcb01d2` |
| `npu_top.v` | `ad791da4f86d6392fe7dd5fb78e5218a3544cae9550317c0b95e7a0464b97c82` |

Only the GDS differs. It adds four NWell strips, 198.6432 µm² in total, and
restores the record order of the SRAM cells. No metal, via, device or pin
changed. The extraction models no NWell, so it cannot show an effect of the
strips.

## Evidence for §5.2

**(a) and (b) 100 MHz fails.** [Extracted STA at 10 ns](../../flow/par/records/20270101T191111Z/timing/summary.json)
fails slow setup at all 32 `wb_dat_o` outputs. Worst slack is −2.038569 ns
and setup TNS is −59.773026 ns. On the [worst path](../../flow/par/records/20270101T191111Z/timing/slow.log.gz)
bank 3's `A_CLK` arrives at 1.086623 ns, the SRAM takes 7.474858 ns to
`A_DOUT[28]` and the path to `wb_dat_o[28]` takes 1.477088 ns. Arrival is
10.038569 ns against an 8 ns deadline. Hold and the slew, capacitance,
fanout and pulse-width checks pass.

**(c) A further attempt fails.** A [sizing run](../../flow/par/records/20270101T191111Z/placement/resize.tcl)
on a copy of the filled database kept the RTL, clock and I/O delays and
resized 54 cells. After legalization the
[placement estimate](../../flow/par/records/20270101T191111Z/placement/resize.log.gz)
still misses at all 32 outputs, worst slack −2.517195 ns and TNS
−74.425545 ns. The same estimate gave −2.534624 ns and −75.942619 ns before
resizing, so compare the attempt with that, not with the extracted
−2.038569 ns. The attempt was not routed. The [first routed implementation](DR-0002-routed-clock.md#evidence-for-the-fallback)
of the same RTL and target also failed, by 4.382179 ns.

**(d) 50 MHz passes.** [Extracted STA at 20 ns](../../flow/par/records/20270101T191111Z/timing-50/summary.json)
passes §5.1 at all three pairings. Only the period changes.

| Pairing | Setup slack at 10 ns | Setup slack at 20 ns | Hold slack at both |
|---|---:|---:|---:|
| Slow | −2.038569 ns | +7.961431 ns | +0.037329 ns |
| Typical | +1.867863 ns | +11.867864 ns | +0.099349 ns |
| Fast | +4.077963 ns | +14.077963 ns | +0.055160 ns |

At 20 ns every TNS and every electrical violation count is zero. The checks
reach all 4,475 clock pins, including both clocks on each SRAM.

## Assumptions and limits

The [assumptions of DR-0002](DR-0002-routed-clock.md#timing-assumptions)
apply: zero clock uncertainty, no derate, 2 ns input and output delays for
setup and hold, ideal ports and one nominal RC model. The fast pairing uses
−40 °C cells and −55 °C SRAM. The 37.329 ps hold margin has no allowance for
uncertainty or I/O changes. That path runs from register `_098651_` to
bank 3 `A_DIN[14]`, and its launch and capture clocks use different buffer
branches.

The effect of floating fill on capacitance is unmeasured. The SPEF of the
filled layout equals the unfilled #15 SPEF except for its date, so the
extraction shows no effect from the 352,516 fill shapes. Bound that effect
before R7 signoff.

## SRAM and consequences

The [comparison in DR-0002](DR-0002-routed-clock.md#sram-choice-reopened)
still holds, because the failing path has the same clock slew, load and SRAM
delay. Both alternatives are estimated to miss by about 1 ns before their
extra word select.

At 50 MHz a fixed cycle count takes twice as long as at the target. The
calculated array peak is 3.2 GMAC/s instead of 6.4 GMAC/s. Host transfers
limit end-to-end rates to at most 0.4 GMAC/s with both operands reloaded per
tile and 0.8 GMAC/s with one reloaded
([§3.2](../target-spec.md#32-port-bandwidth-at-array_n--8)). These follow from
the architecture. Silicon speed, workload throughput and power are
unmeasured.
