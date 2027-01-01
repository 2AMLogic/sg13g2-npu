#!/usr/bin/env bash
#
# verification/check-all.sh -- the CI gate's commands, in one copy.
# .github/workflows/verification.yml runs this; so can you.
#
#   ./verification/check-all.sh
#
# Needs iverilog 13.0 and cocotb (verification/requirements.txt; .venv is used
# when present). The macro-wrapper steps need the pinned PDK views, which are
# fetched first (flow/pdk/fetch.py). Every step runs even after a failure; the
# exit status is non-zero if any step failed. Run records go to
# verification/records/ (append-only; override with RECORDS_DIR).
#
# The gate always runs the whole suite: inherited test selectors and run
# overrides are cleared, and every run states how many cases it must execute.
# To run a subset, call verification/runner.py directly.

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "${HERE}")"
cd "${REPO_ROOT}" || exit 2

PY="${PYTHON:-python3}"
[ -x "${REPO_ROOT}/.venv/bin/python" ] && PY="${REPO_ROOT}/.venv/bin/python"

command -v iverilog >/dev/null || { echo "error: iverilog not on PATH" >&2; exit 2; }
"${PY}" -c 'import cocotb' >/dev/null 2>&1 \
  || { echo "error: cocotb not importable by ${PY}" >&2; exit 2; }

# The gate runs with no inherited selectors, overrides or test knobs.
for v in TESTCASE COCOTB_TESTCASE COCOTB_TEST_FILTER COCOTB_TEST_MODULES \
  TEST_MODULE TEST_DIR HDL_TOPLEVEL HDL_SOURCES HDL_PARAMS HDL_DEFINES \
  HDL_NETLIST NPU_NETLIST NPU_RANDOM_RUNS NPU_CLOCK_PERIOD_NS \
  NPU_RESULTS_FILE ARRAY_N DEPTH_WORDS; do
  if [ -n "${!v+set}" ]; then
    echo "note: ignoring ${v} from the environment"
    unset "${v}"
  fi
done

FAIL=0
step() {
  local name="$1"; shift
  echo "== step: ${name}"
  if "$@"; then echo "PASS  ${name}"; else echo "FAIL  ${name}"; FAIL=1; fi
}

step "upstream pin" "${PY}" verification/check_upstream.py
step "four-SRAM archive and extracted timing" "${PY}" -m unittest discover -s flow/par
step "layout preflight unit tests" "${PY}" -m unittest discover -s layout
step "PDK views" "${PY}" flow/pdk/fetch.py
for t in test_runner_count.py test_runner_skips.py test_runner_env.py test_source_list.py \
  test_golden.py; do
  step "unittest ${t}" "${PY}" -m unittest discover -s verification/tests -p "${t}"
done

. "${REPO_ROOT}/rtl/sources.sh"
npu_seam_dirs
mapfile -t SRC < <(npu_rtl_files "${RTL_DIR}"; npu_seam_file "${PDK_DIR}")
MODELS="$(npu_macro_models)" || exit 2
mapfile -t MODEL <<<"${MODELS}"
RUN=(env EXPECT_ICARUS=13.0 "${PY}" verification/runner.py)
MACRO=(--define NPU_SRAM_MACRO --define FUNCTIONAL)

# The full suite with behavioural banks, then with the SG13G2 macro wrapper.
# test_shared_bank_boundary is ARRAY_N = 4 only.
for n in 8 4; do
  case "${n}" in
    8) SUITE=(--require-tests 27 --exact-skips)
       for boundary in shared={A,B}/side={below,above}; do
         SUITE+=(--allow-skip "test_shared_bank_boundary/${boundary}")
       done ;;
    4) SUITE=(--require-tests 31 --exact-skips) ;;
  esac
  step "bitexact N=${n}, behavioural banks" "${RUN[@]}" --param "ARRAY_N=${n}" \
    "${SUITE[@]}"
  step "bitexact N=${n}, SG13G2 macro wrapper" "${RUN[@]}" --param "ARRAY_N=${n}" \
    "${SUITE[@]}" --sources "${SRC[@]}" "${MODEL[@]}" "${MACRO[@]}"
done

# The bank on its own ports (read-data hold), both bodies.
BANK="$(npu_seam_file "${PDK_DIR}")"
BANK_RUN=("${RUN[@]}" --test-module test_sram_bank --toplevel npu_sram_bank
  --require-tests 1)
# 1024 words is the ARRAY_N=8 bank, 512 the ARRAY_N=4 one.
for depth in 1024 512; do
  step "sram bank ${depth}, behavioural" "${BANK_RUN[@]}" \
    --param "DEPTH_WORDS=${depth}" --sources "${BANK}"
  step "sram bank ${depth}, SG13G2 macro wrapper" "${BANK_RUN[@]}" \
    --param "DEPTH_WORDS=${depth}" --sources "${BANK}" "${MODEL[@]}" "${MACRO[@]}"
done

# Negative control: a one-bit RTL error must fail the suite.
step "check_mutation.sh 8" "${HERE}/check_mutation.sh" 8
step "check_mutation.sh 4" "${HERE}/check_mutation.sh" 4

exit "${FAIL}"
