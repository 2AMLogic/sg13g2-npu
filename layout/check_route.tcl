# Recheck the filled database without rerouting it. Keep a fresh report
# for both checks even if the first one produces markers.
set route flow/build/par
read_db $route/npu_top_route.odb
set_routing_layers -signal Metal2-TopMetal2
set routed [design_is_routed -verbose]
puts "design_is_routed: $routed"
drt::check_drc -output_file $route/check_drc.rpt
check_antennas -report_file $route/check_antenna.rpt
write_verilog $route/npu_top.v -remove_cells {sg13g2_fill_1 sg13g2_fill_2}
write_def $route/npu_top.def
if {!$routed || [file size $route/check_drc.rpt] || [file size $route/check_antenna.rpt]} {
    error "Routing or antenna check failed"
}
