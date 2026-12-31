# sg13g2-npu

An INT8 MAC-array edge NPU on the [IHP SG13G2](https://github.com/IHP-GmbH/IHP-Open-PDK) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — cocotb + Icarus for verification, Yosys and OpenROAD for implementation.

This IHP SG13G2 port of [`sky130-npu`](https://github.com/2AMLogic/sky130-npu)
implements an output-stationary `8 × 8` (`64`-MAC) `INT8 × INT8 → INT32`
accelerator with bias, requantization, ReLU and four SRAM banks (`16 KB` total).
The RTL passes bit-exact simulation against the integer golden model and
synthesizes to `sg13g2_stdcell`. Placement and routing are pending.

## Status

```
Area (measured, post-layout): not yet measured
Design stage: spec
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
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

**Early implementation.** The `sky130-npu` RTL is pinned
([`upstream.lock.json`](upstream.lock.json)), an SG13G2 SRAM bank wrapper exists,
and the integer-golden cocotb suite passes in RTL simulation with behavioural
banks and with the PDK's SRAM Verilog models. `npu_top` synthesizes onto
`sg13g2_stdcell`, with pre-layout STA recorded in
[`flow/synth/records/`](flow/synth/records/). Nothing has been placed, routed,
taped out or measured, and no timing closure is claimed.

**What does not exist yet:** no gate-level simulation, no floorplan or routed
GDS, no DRC/LVS/ERC.

**Not being built yet, and what it waits on:**

- **Macro-dominated floorplan, PDN, and multi-corner STA.** `sky130-npu` showed
  that 4-macro placement, power-strap halo routing, and slow-corner SRAM Liberty
  views set the signoff clock; the PDN rules must be wired cleanly for SG13G2
  before claiming timing closure. The requirements are in
  [`spec/target-spec.md`](spec/target-spec.md), sections 5 and 6.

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
| Signoff clock (`f_clk`, post-route STA slow corner) | OPEN. Draft target 100 MHz on `sg13g2_stdcell` (fallback 50 MHz matching `sky130-npu`), gated on slow-corner SRAM `.lib` coverage | 150 MHz |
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
layout/        physical verification (DRC/LVS) + its tooling; artifact locations set by the adopted flow
measurements/  silicon characterization (empty until tape-out)
rtl/           Verilog sources
spec/          ratified spec + decision records
verification/  cocotb testbenches
WORK_PLAN.md   Guide snapshot of the GitHub backlog
WORK_LOG.md    merged pull requests and closed issues
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
