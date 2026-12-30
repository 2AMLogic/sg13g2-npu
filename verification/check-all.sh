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

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "${HERE}")"
cd "${REPO_ROOT}" || exit 2

PY="${PYTHON:-python3}"
[ -x "${REPO_ROOT}/.venv/bin/python" ] && PY="${REPO_ROOT}/.venv/bin/python"

command -v iverilog >/dev/null || { echo "error: iverilog not on PATH" >&2; exit 2; }
"${PY}" -c 'import cocotb' >/dev/null 2>&1 \
  || { echo "error: cocotb not importable by ${PY}" >&2; exit 2; }

FAIL=0
step() {
  local name="$1"; shift
  echo "== step: ${name}"
  if "$@"; then echo "PASS  ${name}"; else echo "FAIL  ${name}"; FAIL=1; fi
}

step "upstream pin" "${PY}" verification/check_upstream.py
step "PDK views" "${PY}" flow/pdk/fetch.py
for t in test_runner_count.py test_source_list.py test_golden.py; do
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
for n in 8 4; do
  step "bitexact N=${n}, behavioural banks" "${RUN[@]}" --param "ARRAY_N=${n}"
  step "bitexact N=${n}, SG13G2 macro wrapper" "${RUN[@]}" --param "ARRAY_N=${n}" \
    --sources "${SRC[@]}" "${MODEL[@]}" "${MACRO[@]}"
done

# The bank on its own ports (read-data hold), both bodies.
BANK="$(npu_seam_file "${PDK_DIR}")"
BANK_RUN=("${RUN[@]}" --test-module test_sram_bank --toplevel npu_sram_bank)
# 1024 words is the ARRAY_N=8 bank, 512 the ARRAY_N=4 one. test_sram_bank's
# highest address is 0x2AA, so it only fits the 1024-word bank.
step "sram bank, behavioural" "${BANK_RUN[@]}" --param DEPTH_WORDS=1024 \
  --sources "${BANK}"
step "sram bank, SG13G2 macro wrapper" "${BANK_RUN[@]}" --param DEPTH_WORDS=1024 \
  --sources "${BANK}" "${MODEL[@]}" "${MACRO[@]}"

# Negative control: a one-bit RTL error must fail the suite.
step "check_mutation.sh 8" "${HERE}/check_mutation.sh" 8
step "check_mutation.sh 4" "${HERE}/check_mutation.sh" 4

exit "${FAIL}"
