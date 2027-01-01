# DR-0002 – Routed clock for the four-bank NPU

Status: RATIFIED for the R6 50 MHz fallback on the #15 route only

Spec: [§5.2](../target-spec.md#52-frequencies) and row R6. Issue: #15.
Kind: spec row (EE and market review both apply). As with
[DR-0001](DR-0001-target-spec.md), this status takes effect on merge, after
independent EE and market reviewers approve the PR's current head. Neither
may have authored the PR or the design. A new push requires both reviews
again. The [24-hour operator veto](../../.loom/docs/ratification-lane.md#the-post-merge-veto)
applies.

## Decision

1. **Report "100 MHz target not met".** Keep that statement beside every
   50 MHz claim.
2. Use the 50 MHz fallback in [§5.2](../target-spec.md#52-frequencies) as
   the signoff clock for the [four-bank route](../../flow/par/records/20270101T143424Z/record.json)
   submitted for #15. The evidence below meets conditions (a) to (c) and
   the 50 MHz run in (d). This record is the other half of (d).
3. Retain the four `RM_IHPSG13_2P_1024x32_c2_bm_bist` macros. DR-0001
   requires this choice to be reopened. See [SRAM choice](#sram-choice-reopened).

The 100 MHz implementation target, all of [§5.1](../target-spec.md#51-pass-rule)
and the optional 110 MHz stretch are unchanged. Stretch, R4 and R7 remain
deferred. This decision covers only the recorded implementation and timing
assumptions. It grants no layout waiver or signoff for #4.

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
   The 10.038569 ns arrival misses the 8 ns deadline by 2.038569 ns.
   Setup TNS is −59.773026 ns.
3. On that same detailed route and extracted SPEF, only the clock period
   changes for the [50 MHz sweep](../../flow/par/records/20270101T143424Z/timing-50/summary.json).
   All three pairings pass §5.1. The smallest setup and hold slacks are
   +7.961431 ns and +0.037329 ns, both at slow. Both TNS values are
   zero in every view. The [reports and SDC](../../flow/par/closure.md#extracted-timing)
   cover all 4,475 clocks and 10,166 register and macro data pins.

## Timing assumptions

The results in both sweeps depend on these [STA settings](../../flow/par/sta.tcl):

- Clock uncertainty is zero and no timing derate is applied.
- One nominal RC model serves all three device pairings.
- The 2 ns input and output delays apply to hold as well as setup.
- Ports are ideal. No output load or input transition is set.
- The fast pairing uses −40 °C cells and −55 °C SRAM. Both libraries
  lack low-voltage cold and skewed-process views.

§5.1 permits these settings. DR-0001 defers the I/O budget and clock
uncertainty. The 37.329 ps hold margin is small and includes no allowance
for either. Recheck all corners after a physical change or a change to
any assumption above.

## SRAM choice reopened

[DR-0001](DR-0001-target-spec.md#sram-choice) says to reopen the choice
among three options if #4 cannot meet 100 MHz because of the macro read path.
That has happened. `npu_host.v` drives `wb_dat_o` combinationally from the
bank read data, and the SRAM takes 7.474858 ns of the 10.038569 ns arrival.

With the same clock latency and output path, the SRAM would need a
clock-to-output of at most 5.436289 ns (7.474858 − 2.038569). The table
interpolates the rising `CLK` to `DOUT` delay in each slow Liberty at the
failing path's 0.127239 ns clock slew and 0.006794 pF load. The table minimum
is the smallest rise or fall value at any slew and load. All three minimums
are above 5.436 ns. The [record](../../flow/par/records/20270101T154353Z/record.json)
includes the script and results.

| Option per bank | Slow Liberty blob | Delay on this path | Table minimum | Estimated slack at 100 MHz |
|---|---|---:|---:|---:|
| 1 × `2P_1024x32` (selected) | `88af471446a9` | 7.475 ns | 7.298 ns | −2.039 ns (extracted) |
| 1 × `1P_512x64` | `1f907e69cd05` | 6.476 ns | 6.307 ns | −1.039 ns |
| 2 × `1P_512x32`, parity split | `5bf9f229d15a` | 6.441 ns | 6.272 ns | −1.004 ns |

The last two slacks are estimates, not routed results, and they are
optimistic. Each option also needs a registered 2:1 word select between the
macro and the 32-bit read port. The table omits its delay.

**Retain the selected macro.** Neither alternative closes the miss, and both
cost something the selected macro does not:

- The 64-bit macro has one port. A wrapper could merge the two aligned reads
  at `8 × 8`. At `4 × 4` the pinned RTL lets the host write a bank while the
  array reads it, which one port cannot serve without a stall the bank
  interface does not have.
- The parity split has the same conflict when both accesses fall in one half.
  It also needs eight macros to place and power.

Both remain smaller (0.600 and 0.638 mm² against 1.057 mm² of macro outlines).
No area bound exists, so area does not change this decision.

No SRAM decision is left open by this record. #4 owns any later reopening,
with a new record, if an area bound rules out the selected macro or if a
change to the I/O budget or read path leaves a miss of about 1 ns or less.
Relaxing the output delay alone is not enough: this path arrives after 10 ns
even with none. A read pipeline stage changes the pinned RTL and is outside
#15.

## Consequences

The fallback doubles the time for a fixed cycle count relative to the
target. It keeps the specified interface and cycle behavior without
changing the RTL or assuming a smaller external timing budget. These rates
follow from the cycle counts in [§3.2](../target-spec.md#32-port-bandwidth-at-array_n--8):

| Calculated rate | 100 MHz (not met) | 50 MHz |
|---|---:|---:|
| Array peak | 6.4 GMAC/s | 3.2 GMAC/s |
| Busy-cycle average at `K = 256` | 5.6 GMAC/s | 2.8 GMAC/s |
| Upper bound, both operands reloaded | 0.8 GMAC/s | 0.4 GMAC/s |
| Upper bound, one operand reloaded | 1.6 GMAC/s | 0.8 GMAC/s |

They are not throughput measurements. 50 MHz is a post-route STA result,
not silicon performance. A part with the same clock can do different work
per cycle. No power result follows from the clock.
