read_db flow/build/par/npu_top_route.odb
design_is_routed -verbose
check_antennas -report_file flow/build/par/antenna.rpt
write_def flow/build/par/npu_top.def
write_verilog flow/build/par/npu_top.v -remove_cells {sg13g2_fill_1 sg13g2_fill_2}
help *drc*
