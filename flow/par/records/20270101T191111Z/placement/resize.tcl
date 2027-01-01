# A separate 100 MHz placement repair attempt. Discard the scratch
# database. Only the original routed, filled database is used for signoff.
set pdk flow/build/pdk/ihp-sg13g2/libs.ref
read_liberty $pdk/sg13g2_stdcell/lib/sg13g2_stdcell_slow_1p08V_125C.lib
read_liberty $pdk/sg13g2_sram/lib/RM_IHPSG13_2P_1024x32_c2_bm_bist_slow_1p08V_125C.lib
read_db flow/build/par/npu_top_route.odb
set_cmd_units -time ns -capacitance pF
create_clock -name clk -period 10 [get_ports clk]
set_clock_uncertainty 0 [get_clocks clk]
set_input_delay 2 -clock clk [all_inputs -no_clocks]
set_output_delay 2 -clock clk [all_outputs]
set_propagated_clock [all_clocks]
set_max_transition 0.4 [current_design]
set_dont_use {sg13g2_lgcp_1 sg13g2_sighold sg13g2_slgcp_1 sg13g2_sdfbbp_1 sg13g2_dfrbp_2}
# Placement estimates use Metal2 for data and Metal3 for clocks with
# the same layer RC as the four-bank P&R run. No extracted STA claim.
set_layer_rc -layer Metal2 -resistance [sta::resistance_sta_ui 2.53519] -capacitance [sta::capacitance_sta_ui 1.69121e-16]
set_layer_rc -layer Metal3 -resistance [sta::resistance_sta_ui 1.54329] -capacitance [sta::capacitance_sta_ui 1.82832e-16]
set_wire_rc -signal -layer Metal2
set_wire_rc -clock -layer Metal3
proc estimate {stage} {
    puts "Placement check $stage"
    estimate_parasitics -placement
    report_worst_slack -max -digits 6
    report_tns -max -digits 6
    report_checks -path_delay max -format full_clock_expanded -digits 6 -fields {slew cap fanout}
    report_check_types -max_delay -violators -format end -digits 6 -no_line_splits
}
remove_fillers
estimate before
repair_timing -setup -repair_tns 100 -skip_buffer_removal -skip_buffering -skip_gate_cloning -verbose
detailed_placement
check_placement -verbose
estimate after
write_verilog attempt.v
