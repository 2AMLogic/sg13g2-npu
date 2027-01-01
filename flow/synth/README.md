# flow/synth -- synthesis and pre-layout STA

```
python3 flow/pdk/fetch.py     # pinned PDK views (flow/pdk/pins.json), sha256-checked
TERM=xterm python3 flow/synth/run.py  # Yosys + OpenSTA (in openroad); adds records/<run>/
```

`npu_top` at `ARRAY_N = 8` is mapped onto `sg13g2_stdcell` (typ Liberty by default), with
the four SRAM macros as blackboxes. `records/` is append-only; scratch output,
including the netlist, goes to `flow/build/synth/` (not committed).

The default mapping uses one tie-high and one tie-low cell.
For the [four-SRAM route](../par/README.md#reproduce-the-distributed-tie-route),
use `TERM=xterm python3 flow/synth/run.py --distribute-ties`. This omits `-singleton`
from `hilomap` to give each constant load its own tie driver.

The [second route](../par/closure.md) adds `--booth-map` to
`--distribute-ties`. It selects Booth multipliers, keeps Yosys's adder
structure through generic synthesis and maps directly with ABC `&nf`
against slow Liberty. The [synthesis record](records/20270101T123931Z-5aa2d176/record.json)
includes the netlist hash, cell counts and pre-layout checks.

Read the timing numbers for what they are. The netlist is unplaced and
unbuffered, the clock is ideal and there are no wires, so high-fanout nets
dominate the delays (and are far outside the Liberty slew/load tables, where the
delay is extrapolated). They are **not** a prediction of the post-route clock,
and no timing closure is claimed. The 10 ns period is the README's draft
target, not a ratified signoff clock (issue #1).
