# 0001 — SRAM macro for a logical bank

Status: proposed

For issue #1 to ratify or overturn. Raised by issue #2.

## Context

The bank contract the pinned RTL relies on is **1rw1r**: one read/write port and
one read-only port, 32-bit, byte write mask, 1-cycle read latency, read data held
until the next enabled read on that port. At `ARRAY_N = 8`, `npu_banks.v` reads
operand word 0 on the R port and word 1 on the RW port in the same cycle. At
`ARRAY_N = 4` it lets the host, or a result write, use a bank's RW port while the
R port is reading that bank.

The README's draft target spec says `4 × 4 KB` **single-port** SG13G2 macros.

## Decision

One dual-port macro per logical bank, inside `rtl/pdk/sg13g2/npu_sram_bank.v`
only:

| Size | Banks | Macro | Total |
|---|---|---|---|
| `ARRAY_N = 8` (target) | 4 × 4 KB | 4 × `RM_IHPSG13_2P_1024x32_c2_bm_bist` | 16 KB |
| `ARRAY_N = 4` (fallback) | 2 × 2 KB | 2 × `RM_IHPSG13_2P_512x32_c2_bm_bist` | 4 KB |

PDK: `IHP-GmbH/IHP-Open-PDK` at `5cccb161f7492697cfa52eb14dc03beb00bdca9e`
(v0.3.0). Port A is the RW port, port B the R port, BIST is tied off and both
`*_DLY` pins are tied to 1 as the macro datasheet requires.

## Alternatives

- **One `RM_IHPSG13_1P_1024x32` per bank.** Cannot do two accesses in a cycle,
  so it cannot meet the contract.
- **Two `RM_IHPSG13_1P_512x32` per bank, split by address parity** (8 macros).
  The two operand words always differ in parity, but the other two-port cases do
  not: at `ARRAY_N = 4` a host access or a result write can have the same parity
  as the concurrent R-port read. The wrapper has no stall output, and
  `npu_banks.v` (which grants the host) is pinned. So this would need an RTL
  change outside the seam.

## Consequences

- **Deviates from the draft spec wording** ("single-port"). The README table is
  not edited here; issue #1 decides.
- **Area.** Liberty area is 264167 µm² per 2P 1024x32 against 140183 µm² per 1P
  1024x32: about 1.06 mm² for four banks against 0.56 mm². The parity split
  would have been about 0.64 mm² (8 × 79720 µm²), so this choice costs roughly
  0.42 mm² of macro area over it. These are Liberty figures, not a floorplan.
- Four macros to place, not eight.
- The macro registers its output and holds it, so the wrapper needs no hold
  register or read mux.
- The PDK ships slow, typ and fast Liberty for both macros. The fast view is at
  −55 °C while the fast stdcell view is at −40 °C.
