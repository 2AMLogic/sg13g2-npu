# On checkpoint reload, TritonRoute reported DRT-0218 on a set of
# local nets. Replace their guides with Metal2 and Metal3 over the
# routing bin and its neighbors. Never alter pins or actual wires.
proc repair_local_guides {names} {
    set block [ord::get_db_block]
    set m2 [[ord::get_db_tech] findLayer Metal2]
    set m3 [[ord::get_db_tech] findLayer Metal3]
    foreach name $names {
        set net [$block findNet $name]
        if {$net eq "NULL" || [$net isSpecial]} {error "Invalid local signal $name"}
        set g [lindex [$net getGuides] 0]
        set box [$g getBox]
        set wide [odb::Rect new [expr {[$box xMin]-7200}] [expr {[$box yMin]-7200}] \
                  [expr {[$box xMax]+7200}] [expr {[$box yMax]+7200}]]
        $net clearGuides
        foreach m [list $m2 $m3] {odb::dbGuide_create $net $m $m $wide 0}
        $wide -delete
    }
    puts "Rebuilt [llength $names] local guide pairs"
}
