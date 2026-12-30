# shellcheck shell=bash
#
# rtl/sources.sh -- which files are the design, and where the PDK seam is.
# Sourced, not run. Adapted from sky130-npu (see upstream.lock.json).
# REPO_ROOT must be set first.
#
# verification/runner.py builds the same list in Python (a cocotb entry point
# must not need a shell); verification/tests/test_source_list.py holds the two
# together, and the files on disk to the list.

[ -n "${REPO_ROOT:-}" ] || { echo "sources.sh: REPO_ROOT must be set before sourcing" >&2; exit 2; }

# The 7 PDK-independent RTL files, in the order the tools read them.
NPU_MODULES=(npu_top npu_host npu_ctrl npu_banks npu_array npu_pe npu_requant)

# The seam: the bank wrapper is the one design file that lives under PDK_DIR.
NPU_SEAM_BANK=npu_sram_bank

npu_resolve() {
  case "${1?npu_resolve: path}" in
    /*) printf '%s\n' "$1" ;;
    *)  printf '%s\n' "${REPO_ROOT}/$1" ;;
  esac
}

# Sets RTL_DIR and PDK_DIR from NPU_RTL_DIR / NPU_PDK_DIR.
npu_seam_dirs() {
  # shellcheck disable=SC2034  # both are read by the sourcing script
  RTL_DIR="$(npu_resolve "${NPU_RTL_DIR:-rtl}")"
  # shellcheck disable=SC2034  # both are read by the sourcing script
  PDK_DIR="$(npu_resolve "${NPU_PDK_DIR:-rtl/pdk/sg13g2}")"
}

npu_rtl_files() {
  local dir="${1-}" f
  for f in "${NPU_MODULES[@]}"; do
    printf '%s%s.v\n' "${dir:+${dir}/}" "${f}"
  done
}

npu_seam_file() {
  local dir="${1-}"
  printf '%s%s.v\n' "${dir:+${dir}/}" "${NPU_SEAM_BANK}"
}

# The PDK's Verilog models for the bank macros, as fetched by flow/pdk/fetch.py.
# NPU_SG13G2_PDK overrides the download location.
npu_macro_models() {
  local dir f
  dir="$(npu_resolve "${NPU_SG13G2_PDK:-flow/build/pdk}")/ihp-sg13g2/libs.ref/sg13g2_sram/verilog"
  for f in RM_IHPSG13_2P_1024x32_c2_bm_bist RM_IHPSG13_2P_512x32_c2_bm_bist RM_IHPSG13_2P_core_behavioral_bm_bist_ideal; do
    [ -f "${dir}/${f}.v" ] || {
      printf 'error: %s/%s.v missing; run flow/pdk/fetch.py\n' "${dir}" "${f}" >&2
      return 1
    }
    printf '%s\n' "${dir}/${f}.v"
  done
}
