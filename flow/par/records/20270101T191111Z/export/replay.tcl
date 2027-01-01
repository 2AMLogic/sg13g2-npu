read_db flow/build/par/npu_top_route.odb
set_routing_layers -signal Metal2-TopMetal2
puts "design_is_routed: [design_is_routed -verbose]"
check_antennas -report_file export/antenna.rpt
write_verilog export/npu_top.v -remove_cells {sg13g2_fill_1 sg13g2_fill_2}
write_def export/npu_top.def
