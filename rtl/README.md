# rtl

The NPU RTL, pinned from [`sky130-npu`](https://github.com/2AMLogic/sky130-npu)
at the commit in [`../upstream.lock.json`](../upstream.lock.json).

- `npu_*.v` (7 files): **byte-identical to upstream. Do not edit here.**
  `verification/check_upstream.py` fails if one changes.
- `pdk/sg13g2/npu_sram_bank.v`: the only PDK-specific module. Behavioural body by
  default; `-DNPU_SRAM_MACRO` wraps the IHP dual-port SRAM macro (see
  [decision 0001](../spec/decisions/0001-sram-bank-macro.md), proposed).
- `sources.sh`: the file list.

Comments inside the pinned files refer to upstream's own spec and decision
records (`spec/npu.md`, "decision 0005", and so on), which live in `sky130-npu`.
