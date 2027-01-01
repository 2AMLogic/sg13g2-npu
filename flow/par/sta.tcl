# Run from the repository root with CORNER=slow, typ or fast. Use separate
# OpenSTA sessions so propagated-clock and electrical reports are per pair.
set pdk flow/build/pdk/ihp-sg13g2
set route flow/build/par
set view $::env(CORNER)
set period 10
if {[info exists ::env(PERIOD_NS)]} {set period $::env(PERIOD_NS)}
if {$period ni {10 20}} {error "Expected a 10 or 20 ns clock"}
lassign [dict get {
    slow {slow_1p08V_125C slow_1p08V_125C}
    typ  {typ_1p20V_25C   typ_1p20V_25C}
    fast {fast_1p32V_m40C fast_1p32V_m55C}
} $view] cells ram
read_liberty $pdk/libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_${cells}.lib
read_liberty $pdk/libs.ref/sg13g2_sram/lib/RM_IHPSG13_2P_1024x32_c2_bm_bist_${ram}.lib
read_db $route/npu_top_route.odb

# Use the PDK's default nominal interconnect model for all device corners.
if {$view eq "slow" && $period == 10} {
    define_process_corner -ext_model_index 0 X
    extract_parasitics -ext_model_file $pdk/libs.tech/librelane/openrcx/IHP_rcx_patterns.rules
    write_spef $route/npu_top.spef
}
read_spef $route/npu_top.spef
report_parasitic_annotation -report_unannotated
create_clock -name clk -period $period [get_ports clk]
set_clock_uncertainty 0 [get_clocks clk]
set_input_delay 2 -clock clk [all_inputs -no_clocks]
set_output_delay 2 -clock clk [all_outputs]
set_propagated_clock [get_clocks clk]
if {![check_setup -verbose] || ![get_property [get_clocks clk] is_propagated]} {
    error "Incomplete timing constraints or ideal clock"
}
set data [all_registers -data_pins]
if {![llength $data] || [lsort $data] ne [lsort [all_registers -clock clk -data_pins]]} {
    error "Unclocked register or macro data pins"
}
puts "Constrained register/macro data pins: [llength $data]"
puts "Propagated period: $period ns"
if {[info exists ::env(STA_OUT)]} {
    write_sdc -no_timestamp $::env(STA_OUT)/$view.sdc
}
report_clock_latency -digits 6

# all_registers includes both active clock inputs of every SRAM. Compare
# against the actual flop and macro pins too, in case a view drops a clock.
set expected [get_pins {*/CLK */A_CLK */B_CLK}]
set clocks [all_registers -clock clk -clock_pins]
if {[lsort -unique $expected] ne [lsort -unique $clocks]} {
    error "active register/SRAM clock coverage differs from implemented sinks"
}
puts "Clock sinks: [llength $clocks]"
foreach pin $clocks {
    puts "Sink [get_full_name $pin]"
    report_arrival -digits 6 $pin
}
foreach side {max min} {
    report_worst_slack -$side -digits 6
    report_tns -$side -digits 6
    report_checks -path_delay $side -format full_clock_expanded -digits 6 -fields {slew cap fanout}
    report_checks -path_delay $side -to $data -format full_clock_expanded -digits 6 -fields {slew cap fanout}
    report_check_types -${side}_delay -violators -format end -digits 6 -no_line_splits
}
foreach limit {max_slew max_capacitance max_fanout} {
    puts "Check $limit"
    report_check_types -$limit -violators -digits 6 -no_line_splits
}
puts "Check min_pulse_width"
report_check_types -min_pulse_width -max_count 100000 -digits 6 -no_line_splits
puts "Timing reports complete for $view"
