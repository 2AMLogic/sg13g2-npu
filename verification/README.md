# verification

cocotb testbenches. Recorded results are append-only evidence.

```
python3 -m venv .venv && .venv/bin/pip install -r verification/requirements.txt   # Python <= 3.13
./verification/check-all.sh          # the CI gate; needs Icarus 13.0
```

| Run | What it exercises |
|---|---|
| `runner.py --param ARRAY_N=8` / `=4` | `test_bitexact` against the integer golden model, behavioural banks |
| the same with the PDK models and `--define NPU_SRAM_MACRO --define FUNCTIONAL` | the same suite through the SG13G2 wrapper and macro models |
| `test_sram_bank` (depth 1024 and 512) | read-data hold on the bank's ports, both wrapper bodies |
| `check_mutation.sh 8` / `4` | negative control: a one-bit requantizer error must fail |

`ARRAY_N = 8` skips the 4 cases of `test_shared_bank_boundary`, which are
`ARRAY_N = 4` only.

`runner.py` takes the test, seed and results file from its own arguments:
inherited `COCOTB_*` settings (other than logging) do not reach the simulator.
`NPU_RANDOM_RUNS` and `NPU_CLOCK_PERIOD_NS` do, and are recorded.

The gate clears inherited test selectors (`TESTCASE` and the like).
It requires the full count and exact skip names for each block run
(`--require-tests`, `--exact-skips`, `--allow-skip`). Direct runner calls
without `--exact-skips` can still allow all cases of a parametrized test by
function name. The gate also checks the archived route and timing logs.

`FUNCTIONAL` is required with the PDK SRAM models: without it they route inputs
through `$setuphold` delayed nets that Icarus leaves undriven. These are
functional RTL simulations with no timing.

The suite, golden model and workloads are imported from `sky130-npu`
(`../upstream.lock.json` says which files are verbatim). Comments there that name
`spec/` sections or decisions refer to that repository. `records/` holds this
repository's runs only.

## Gate-level replay

The [post-synthesis run](records/20270101T071052Z-dd7ff92a/record.json) used
the [recorded Yosys netlist](../flow/synth/records/20261230T170515Z-72b089f4/record.json)
and the four IHP dual-port SRAM models at PDK commit
`5cccb161f7492697cfa52eb14dc03beb00bdca9e`. The input hashes match the
synthesis record and the pinned models. All 23 applicable cases passed in
one Icarus run with seed 4. The eight skipped cases are listed in the record.
Four bank-boundary cases require a 4×4 array. Three STATUS precedence checks
and the drain/requantizer latency check inspect internal RTL signals and
are unverified at gate level. The [RTL run](records/20261230T180030Z-76462814/record.json)
covers those four checks.

The [four-run replay](../flow/par/records/20270101T074806Z/simulation/summary.json)
used the distributed-tie clock-tree netlist. Its bytes match the routed
Verilog. The [offline checks](../flow/par/README.md#check-the-archive-offline)
expand the 31 cases in `tests/test_bitexact.py`, check each run's selections
and verify the combined 23 passes, zero failures and eight skips. The same
four RTL checks remain unverified on the routed netlist.

To repeat the post-synthesis comparison, follow the [implementation setup](../flow/par/README.md#reproduce-the-distributed-tie-route)
through the preflight. Run `TERM=xterm python flow/synth/run.py` with its default
singleton tie mapping, then
`python flow/par/simulate.py flow/build/synth/npu_top.v`.
This runner distributes the same cases across four Icarus processes and
requires the exact skip list. The standard-cell model and the SRAMs run
without timing. The comparison establishes functional behavior only.
