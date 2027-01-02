# DR-0003 – Clock for the filled four-bank layout

Status: superseded by [DR-0004](DR-0004-final-clock.md) before ratification.
GDS `6571ed5689b7…` is no longer the layout under test. The text below is the
original proposal. It never took effect.

**Proposed. 100 MHz target not met.** This record requires independent
EE and market approval of the same PR head and takes effect only on
merge under the [ratification process](../../.loom/docs/ratification-lane.md).
It covers only the [filled implementation](../../flow/par/records/20270101T191111Z/record.json)
of #16 and the conditions below. It grants no waiver or R7 signoff.

## Decision requested

Apply the [§5.2](../target-spec.md#52-frequencies) 50 MHz fallback to
GDS `6571ed5689b7…`. Keep the 100 MHz target and the existing RTL and
interface. Report **100 MHz target not met** alongside the fallback.
[DR-0002](DR-0002-routed-clock.md) continues to cover only the unfilled
#15 route. Further physical changes require another evaluation.

## Evidence

1. [Extracted STA at 10 ns](../../flow/par/records/20270101T191111Z/timing/summary.json) fails
   slow setup at all 32 `wb_dat_o` endpoints. [Bank 3 bit 28](../../flow/par/records/20270101T191111Z/timing/slow.log.gz)
   arrives at 10.038569 ns against an 8 ns deadline. The path spends
   1.086623 ns reaching `A_CLK`, 7.474858 ns in the SRAM and 1.477088 ns
   from `A_DOUT[28]` to the output. Setup TNS is −59.773026 ns.
2. [An additional placement attempt](../../flow/par/records/20270101T191111Z/placement/resize.tcl)
   targeted all 32 failing endpoints on a copy with the same RTL, clock
   and I/O budget. OpenROAD resized 54 cells. After legalization the
   [placement estimates](../../flow/par/records/20270101T191111Z/placement/resize.log.gz) still
   miss at all 32 outputs, worst slack −2.517195 ns, TNS −74.425545 ns.
   These estimates use Metal2 for signals and Metal3 for clocks. The
   failing placement was discarded. The separate default repair that
   crashed during unbuffering supplies no timing verdict.
3. On the original filled route, [extracted STA at 20 ns](../../flow/par/records/20270101T191111Z/timing-50/summary.json)
   passes §5.1 across all three pairings. The minimum setup and hold
   slacks are +7.961431 ns and +0.037329 ns respectively, with zero
   TNS and zero electrical failures. [The checks](../../layout/four-bank.md#extracted-timing)
   cover all 4,475 propagated clock sinks. Only the period changes.

The assumptions are 2 ns input and output delays for setup and hold,
zero uncertainty, no timing derate, ideal I/O and one nominal OpenRCX
model across all pairings. Fast combines −40 °C cells with −55 °C SRAM.
The new SPEF matches the unfilled SPEF except for its date. The effect
of floating fill on capacitance remains unmeasured.

## SRAM and impact

Keep four `RM_IHPSG13_2P_1024x32_c2_bm_bist` banks. Identical slew, load
and read delay leave the [previous alternative estimates](DR-0002-routed-clock.md#sram-choice-reopened)
applicable. Even omitting extra word selection, the 512 × 64 single-port
and split 512 × 32 options miss by about 1 ns. Neither supports all
simultaneous accesses of the 4 × 4 configuration without arbitration.

At 50 MHz a fixed cycle count takes twice as long and the calculated
peak falls from 6.4 to 3.2 GMAC/s. These are bounds from the architecture.
Silicon speed, workload throughput and power remain unmeasured.
