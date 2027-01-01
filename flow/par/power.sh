#!/usr/bin/env bash
# Run on the route and a copy with the Via4 contacts of one pin removed.
set -euo pipefail
cd "$(dirname "$0")/../.."
route=flow/build/par/npu_top_route.odb
out=flow/build/power
if [[ "$#" == 1 && "$1" == --cts ]]; then
    # This separate pre-route control cannot supply the route verdict.
    route=flow/build/par/npu_top_cts.odb
    out=flow/build/power-cts
elif [[ "$#" != 0 ]]; then
    echo "usage: $0 [--cts]" >&2
    exit 2
fi
mkdir "$out"
audit=(openroad -python flow/par/macro_power.py)
"${audit[@]}" "$route" "$out/endpoints.json" --break-copy "$out/open.odb"
rc=0
"${audit[@]}" "$out/open.odb" "$out/open.json" > "$out/open.log" 2>&1 || rc=$?
test "$rc" -eq 1
jq -e '
  .passed == false and (.endpoints | length == 12) and
  ([.endpoints[] | select(.connected == false)] |
   length == 1 and (.[0] | .pin == "VDDARRAY!" and .net == "VDD" and
     (.instance | contains("g_bank\\[0\\]")) and .metal4_figures == 32 and .reached == 0))
' "$out/open.json"

# PSM must independently name the isolated terminal on the faulty grid.
for variant in intact open; do
    db="$route"
    if [[ "$variant" == open ]]; then db="$out/open.odb"; fi
    for net in VDD VSS; do
        log="$out/$variant-$net.log"
        printf 'read_db %s\ncheck_power_grid -net %s\n' "$db" "$net" > "$out/grid.tcl"
        rc=0
        openroad -no_init -exit "$out/grid.tcl" > "$log" 2>&1 || rc=$?
        if [[ "$variant-$net" == open-VDD ]]; then
            test "$rc" -ne 0
            pin=$(jq -r '.endpoints[] | select(.connected == false) | .instance + "/" + .pin' "$out/open.json")
            grep -F "Unconnected instance $pin " "$log"
            grep -F "Check connectivity failed on VDD" "$log"
        else
            test "$rc" -eq 0
            grep -F "All shapes on net $net are connected." "$log"
        fi
    done
done
