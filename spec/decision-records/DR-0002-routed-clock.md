# DR-0002 – Routed clock for the four-bank NPU

Status: Proposed for R6

This decision is ratified on merge only after
independent EE and market reviewers approve the current PR head. Neither
may have authored the PR or the design. A new push requires both reviews
again. The [24-hour operator veto](../../.loom/docs/ratification-lane.md#the-post-merge-veto)
applies. Until ratification, report **target not met**.

## Decision

Use the 50 MHz fallback in [§5.2](../target-spec.md#52-frequencies)
for the [four-bank route](../../flow/par/records/20270101T143424Z/record.json)
submitted for #15. Retain the 100 MHz implementation target and all of
[§5.1](../target-spec.md#51-pass-rule). This decision covers only the
recorded implementation and timing assumptions. It grants no layout
waiver or signoff for #4.

## Evidence for the fallback

1. The [first committed 100 MHz route](../../flow/par/records/20270101T083330Z/timing/summary.json)
   failed at 308 slow setup endpoints. The [limiting path](../../flow/par/records/20270101T083330Z/timing/slow.log.gz)
   from `_124140_/Q` to `_121995_/D` missed by 4.382179 ns. Setup TNS
   was −290.716492 ns. Slew and capacitance also failed.
2. With the same pinned RTL, four memories, 10 ns target and 2 ns I/O
   delays, the [new implementation](../../flow/par/closure.md)
   changed multiplier and adder mapping, standard-cell placement,
   buffering and routing. The [100 MHz extraction](../../flow/par/records/20270101T143424Z/timing/summary.json)
   clears the electrical limits and internal setup paths. All 32
   `wb_dat_o` outputs still fail slow setup. The
   [worst path](../../flow/par/records/20270101T143424Z/timing/slow.log.gz)
   takes 1.086623 ns to reach bank 3's `A_CLK`, another 7.474858 ns
   to reach `A_DOUT[28]`, and 1.477088 ns to reach `wb_dat_o[28]`.
   The 8 ns deadline leaves −2.038569 ns slack. Setup TNS is −59.773026 ns.
3. On that same detailed route and extracted SPEF, only the clock period
   changes for the [50 MHz sweep](../../flow/par/records/20270101T143424Z/timing-50/summary.json).
   All three pairings pass §5.1. The smallest setup and hold slacks are
   +7.961431 ns and +0.037329 ns, both at slow. Both TNS values are
   zero in every view. The [reports and SDC](../../flow/par/closure.md#extracted-timing)
   cover all 4,475 clocks and 10,166 register and macro data pins.
   The fast pairing uses −40 °C cells and −55 °C SRAM. Both libraries
   lack low-voltage cold and skewed-process views.

## Consequences

The fallback doubles the time for a fixed cycle count relative to the
target. This keeps the specified interface and cycle behavior without
changing the RTL or assuming a smaller external timing budget. No
throughput or power measurement follows from the clock alone. The
37.329 ps hold margin is small. Recheck all corners after a physical
change or a change in clock uncertainty, I/O budget or parasitic model.
