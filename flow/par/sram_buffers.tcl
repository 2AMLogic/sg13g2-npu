# Isolate long SRAM branches from the small output load limits and the
# SRAM input slew limits. The estimated length is the sum of Manhattan
# distances from this pin to its peers. Place the buffers on the logic
# side of the 12 um keepout, then legalize them before global routing.
set count 0
foreach pin [get_pins {*/A_DOUT* */B_DOUT* */A_ADDR* */B_ADDR* */A_DIN*
                       */A_MEN */B_MEN */A_WEN */A_REN */B_REN */A_BM*}] {
    set term [sta::sta_to_db_pin $pin]
    set net [$term getNet]
    if {$net eq "NULL" || [$net getITermCount] < 2} continue
    lassign [$term getAvgXY] ok x y
    if {!$ok} {error "Missing geometry for [get_full_name $pin]"}
    set span 0
    foreach peer [$net getITerms] {
        lassign [$peer getAvgXY] ok a b
        if {!$ok} {error "Missing geometry on [$net getName]"}
        incr span [expr {abs($x-$a) + abs($y-$b)}]
    }
    if {[ord::dbu_to_microns $span] <= 80} continue
    set offset [expr {[[$term getInst] getOrient] eq "MX" ? 25 : -25}]
    set location [list [ord::dbu_to_microns $x] [expr {[ord::dbu_to_microns $y] + $offset}]]
    if {[$term getIoType] eq "OUTPUT"} {
        set target [list -net [get_nets -of_objects $pin]]
    } else {
        set target [list -load_pins $pin]
    }
    insert_buffer -buffer_cell sg13g2_buf_4 {*}$target -location $location \
        -buffer_name sram_buf_ -net_name sram_net_
    incr count
}
puts "SRAM buffers inserted: $count"
detailed_placement
check_placement -verbose
global_connect
