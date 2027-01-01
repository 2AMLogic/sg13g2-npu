# The pinned Liberty counts every antenna diode as a unit load and
# permits eight loads. Split an overloaded branch near the farthest
# functional sink, keeping nearby protection diodes with that sink.
proc split_branch {net} {
    set loads {}
    foreach pin [$net getITerms] {
        lassign [$pin getAvgXY] ok x y
        if {!$ok} {error "Missing geometry on [$net getName]"}
        if {[$pin getIoType] eq "OUTPUT"} {
            set dx $x
            set dy $y
        } else {
            lappend loads [list $pin $x $y]
        }
    }
    set far -1
    foreach load $loads {
        lassign $load pin x y
        if {[[[$pin getInst] getMaster] getName] eq "sg13g2_antennanp"} continue
        set distance [expr {abs($dx-$x) + abs($dy-$y)}]
        if {$distance > $far} {
            set far $distance
            set sx $x
            set sy $y
        }
    }
    set ranked {}
    foreach load $loads {
        lassign $load pin x y
        set name [[$pin getInst] getName]/[[$pin getMTerm] getName]
        lappend ranked [list [expr {abs($sx-$x) + abs($sy-$y)}] $name]
    }
    set group {}
    foreach pair [lrange [lsort -integer -index 0 $ranked] 0 [expr {([llength $loads]-1)/2}]] {
        lappend group [sta::get_pin [lindex $pair 1]]
    }
    set loc [list [ord::dbu_to_microns [expr {($dx+$sx)/2}]] \
                  [ord::dbu_to_microns [expr {($dy+$sy)/2}]]]
    puts "Splitting [$net getName] with [llength $loads] loads"
    insert_buffer -buffer_cell sg13g2_buf_4 -load_pins $group -location $loc \
        -buffer_name diode_buf_ -net_name diode_net_
}

proc balance_diodes {} {
    global_connect
    set overloaded {}
    foreach pin [get_pins -quiet ANTENNA_*/A] {
        set net [[sta::sta_to_db_pin $pin] getNet]
        if {[$net isSpecial] || [$net getITermCount] <= 9} continue
        dict set overloaded [$net getName] $net
    }
    if {![dict size $overloaded]} return
    detailed_placement
    global_route -start_incremental
    dict for {name net} $overloaded {split_branch $net}
    detailed_placement
    check_placement -verbose
    global_connect
    global_route -end_incremental
    report_check_types -max_fanout -violators
}
