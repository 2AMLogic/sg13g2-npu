# flow/synth -- synthesis and pre-layout STA

```
python3 flow/pdk/fetch.py     # pinned PDK views (flow/pdk/pins.json), sha256-checked
python3 flow/synth/run.py     # Yosys + OpenSTA (in openroad); adds records/<run>/
```

`npu_top` at `ARRAY_N = 8` is mapped onto `sg13g2_stdcell` (typ Liberty), with
the four SRAM macros as blackboxes. `records/` is append-only; scratch output,
including the netlist, goes to `flow/build/synth/` (not committed).

Read the timing numbers for what they are. The netlist is unplaced and
unbuffered, the clock is ideal and there are no wires, so high-fanout nets
dominate the delays (and are far outside the Liberty slew/load tables, where the
delay is extrapolated). They are **not** a prediction of the post-route clock,
and no timing closure is claimed. The 10 ns period is the README's draft
target, not a ratified signoff clock (issue #1).
