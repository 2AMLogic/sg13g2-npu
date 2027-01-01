read_db flow/build/par/npu_top_route.odb
puts "===KLT_UNCONNECTED_SUPPLIES_BEGIN==="
proc klt_unconnected_supplies {klt_limit klt_powers klt_grounds} {
  set klt_open {}
  set klt_crossed {}
  foreach klt_inst [[ord::get_db_block] getInsts] {
    foreach klt_iterm [$klt_inst getITerms] {
      set klt_sig [$klt_iterm getSigType]
      if {$klt_sig ne "POWER" && $klt_sig ne "GROUND"} continue
      set klt_net [$klt_iterm getNet]
      if {$klt_net eq "NULL"} {
        set klt_list klt_open
      } else {
        if {$klt_sig eq "POWER"} {
          set klt_rails $klt_grounds
        } else {
          set klt_rails $klt_powers
        }
        if {[$klt_net getName] ni $klt_rails} continue
        set klt_list klt_crossed
      }
      lappend $klt_list "[$klt_inst getName]/[[$klt_iterm getMTerm] getName]"
    }
  }
  puts "KLT_UNCONNECTED_SUPPLY_COUNT [llength $klt_open]"
  foreach klt_term [lrange $klt_open 0 [expr {$klt_limit - 1}]] {
    puts "KLT_UNCONNECTED_SUPPLY $klt_term"
  }
  puts "KLT_CROSSED_SUPPLY_COUNT [llength $klt_crossed]"
  foreach klt_term [lrange $klt_crossed 0 [expr {$klt_limit - 1}]] {
    puts "KLT_CROSSED_SUPPLY $klt_term"
  }
}
if {[catch {klt_unconnected_supplies 20 [list {VDD}] [list {VSS}]} klt_supply_error]} {
  puts "KLT_UNCONNECTED_SUPPLIES_FAILED $klt_supply_error"
}
puts "===KLT_UNCONNECTED_SUPPLIES_END==="
