# sg13g2-npu

An INT8 MAC-array edge NPU on the [IHP SG13G2](https://github.com/IHP-GmbH/IHP-Open-PDK) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — cocotb + Icarus for verification, Yosys and OpenROAD for implementation.

This IHP SG13G2 port of [`sky130-npu`](https://github.com/2AMLogic/sky130-npu)
implements an output-stationary `8 × 8` (`64`-MAC) `INT8 × INT8 → INT32`
accelerator with bias, requantization, ReLU and four SRAM banks (`16 KB` total).
The RTL passes bit-exact simulation against the integer golden model and
synthesizes to `sg13g2_stdcell`. The [implementation flow](flow/par/README.md)
places one IHP dual-port SRAM per bank.

## Status

```
Area (measured, post-layout): not yet measured
Design stage: spec
```

<!-- The two fields above are a fixed-location summary that a
     chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**100 MHz target not met.** The [new four-SRAM route](flow/par/closure.md)
clears routing DRC and antenna checks. [Check the archive offline](flow/par/README.md#check-the-archive-offline)
or inspect the [routed files and reports](flow/par/records/20270101T143424Z/record.json).

- The [merged-GDS and power checks](flow/par/closure.md#routing-and-power)
  find zero signal-to-supply shorts and reach all 448 SRAM supply figures.
- [Extracted timing](flow/par/closure.md#extracted-timing) misses slow
  setup by 2.038569 ns at 100 MHz. All three pairings pass at 50 MHz.
  [DR-0002](spec/decision-records/DR-0002-routed-clock.md) sets 50 MHz as
  the fallback signoff clock for this route only.
- The [filled and patched layout](layout/four-bank.md#current-gds) passes
  the IHP main, density and antenna decks, gate-level LVS and supply ERC.
  The IHP maximal deck has no report on it yet, so layout DRC and the
  measured area remain open in #16.
  [DR-0004](spec/decision-records/DR-0004-final-clock.md) sets the 50 MHz
  fallback for this layout.
- The [pinned RTL](upstream.lock.json) passes with behavioural banks and
  PDK SRAM models. The [functional replay](flow/par/closure.md#functional-checks)
  covers 23 byte-exact cases with eight specified skips at each netlist level.
  Three STATUS precedence checks and the drain/requantizer latency check
  remain RTL-only.

The route carries no waiver, signoff or release.
Measured area requires a DRC-clean, LVS-matched layout under the
[target specification](spec/target-spec.md).

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using IHP SG13G2, not just this repo.

## Target specification

The original draft table below is kept for reference. Section 1 of the
governing specification identifies which rows are set or deferred. For the
draft operating envelope, neither pinned library has a 1.08 V / −40 °C timing
view (sections 3.3 and 4). [Target specification](spec/target-spec.md)

| Parameter | Target | Stretch |
|---|---|---|
| MAC systolic/array geometry | `8 × 8` (`64` MACs), output-stationary `INT8 × INT8 → INT32` accumulation | `16 × 16` (`256` MACs) |
| On-chip banked SRAM | 4 banks, `16 KB` total (`4 × 4 KB` SG13G2 single-port SRAM macros) | 8 banks, `64 KB` |
| Supported operations | Matrix multiply, 2-D convolution (`im2col`), INT32 bias add, per-tensor/channel requantize, ReLU | Depthwise separable convolution |
| Numerical correctness | Bit-exact against the Python integer golden model across all 14+ RTL and post-synthesis/post-route gate-level suites | Bit-level formal multiplier & requantizer equivalence |
| Standard-cell library & supply | `sg13g2_stdcell` + SG13G2 1P SRAM macros, 1.2 V ± 10 % (`1.08–1.32 V`), −40 °C to 125 °C | — |
| Signoff clock (`f_clk`, post-route STA slow corner) | Draft target 100 MHz on `sg13g2_stdcell` (fallback 50 MHz matching `sky130-npu`), gated on slow-corner SRAM `.lib` coverage. 100 MHz not met; 50 MHz fallback set for the #15 route ([DR-0002](spec/decision-records/DR-0002-routed-clock.md)) and the #16 layout ([DR-0004](spec/decision-records/DR-0004-final-clock.md)) | 150 MHz |
| Physical signoff | DRC clean (0 antenna, 0 spacing), gate-level LVS match including SRAM macro pins & power connectivity, `klt erc` clean | — |

Issue #1 takes this target spec through review. A separate EE reviewer and a
separate market reviewer, neither the author of the PR or of the design, read
centrally pinned instructions and record their reviews against the PR's current
head; once every review that applies approves that head, the PR merges without
prior operator sign-off (the operator holds a 24-hour post-merge veto, and
nothing posts `2am/ratification` here). The review instructions are not stored
in this repo, and a new push to the PR starts the reviews over.

## Repo layout

```
flow/          synthesis + place-and-route (Yosys, OpenROAD)
layout/        physical verification (DRC, LVS and supply ERC)
measurements/  silicon characterization (empty until tape-out)
rtl/           Verilog sources
spec/          ratified spec + decision records
verification/  cocotb testbenches
WORK_PLAN.md   Guide snapshot of the GitHub backlog
WORK_LOG.md    merged pull requests and closed issues
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
