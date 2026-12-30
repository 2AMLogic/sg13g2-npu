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

The gate clears inherited test selectors (`TESTCASE` and the like) and fails a
run that does not execute its required number of cases (`--require-tests`,
`--allow-skip`); update the counts in `check-all.sh` when the suite changes.

`FUNCTIONAL` is required with the PDK SRAM models: without it they route inputs
through `$setuphold` delayed nets that Icarus leaves undriven. These are
functional RTL simulations with no timing.

The suite, golden model and workloads are imported from `sky130-npu`
(`../upstream.lock.json` says which files are verbatim). Comments there that name
`spec/` sections or decisions refer to that repository. `records/` holds this
repository's runs only.
