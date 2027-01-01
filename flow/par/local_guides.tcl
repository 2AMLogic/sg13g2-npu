# On reload of the archived pass 0 database, TritonRoute reported
# DRT-0218 on a set of local nets. Replace their guides with Metal2 and
# Metal3 over the routing bin and its neighbors. Stop before clearing any
# guide unless each net has one bin and every pin lies inside the new
# region. Never alter pins or actual wires.
proc repair_local_guides {names} {
    set block [ord::get_db_block]
    set m2 [[ord::get_db_tech] findLayer Metal2]
    set m3 [[ord::get_db_tech] findLayer Metal3]
    set repairs {}
    foreach name $names {
        set net [$block findNet $name]
        if {$net eq "NULL" || [$net isSpecial]} {error "Invalid local signal $name"}
        set bins {}
        foreach guide [$net getGuides] {
            set box [$guide getBox]
            lappend bins [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
        }
        set bins [lsort -unique $bins]
        if {[llength $bins] != 1} {error "Guides of $name span [llength $bins] bins"}
        lassign [lindex $bins 0] x1 y1 x2 y2
        set wide [list [expr {$x1-7200}] [expr {$y1-7200}] [expr {$x2+7200}] [expr {$y2+7200}]]
        lassign $wide x1 y1 x2 y2
        if {[llength [$net getBTerms]]} {error "Block port on local signal $name"}
        foreach pin [$net getITerms] {
            set box [$pin getBBox]
            if {[$box xMin] < $x1 || [$box yMin] < $y1 || [$box xMax] > $x2 || [$box yMax] > $y2} {
                error "Pin of $name lies outside its local guides"
            }
        }
        lappend repairs $net $wide
    }
    foreach {net wide} $repairs {
        set box [odb::Rect new {*}$wide]
        $net clearGuides
        foreach m [list $m2 $m3] {odb::dbGuide_create $net $m $m $box 0}
        $box -delete
    }
    puts "Rebuilt [llength $names] local guide pairs"
}
