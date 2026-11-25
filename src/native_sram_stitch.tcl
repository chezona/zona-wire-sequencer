# Finish the SRAM stripe stitch before LibreLane exports the database.
# The eleven VPWR windows match the verified Zona DEF projection.

namespace eval ::zona_pdn {
    variable cut_centers {429715 482755 535795 588835 641875 677235 850635 903675 956715 1009755 1062795}

    proc split_stripe {box lo hi} {
        if {[llength $box] != 4} { error "box must have exactly 4 elements" }
        foreach v [concat $box [list $lo $hi]] {
            if {![string is integer -strict $v]} { error "noninteger input" }
        }
        lassign $box left bottom right top
        if {!( $left < $right && $bottom < $lo && $lo < $hi && $hi < $top )} { error "impossible bounds" }
        return [list [list $left $bottom $right $lo] [list $left $hi $right $top]]
    }

    proc rectangle {shape} {
        list [$shape xMin] [$shape yMin] [$shape xMax] [$shape yMax]
    }

    proc only {objects description} {
        if {[llength $objects] != 1} { error "Expected one $description" }
        return [lindex $objects 0]
    }

    proc finish {command code result operation} {
        variable cut_centers
        if {$code != 0} { return }
        if {$operation ne "leave" || [lindex $command 0] ne "pdngen"} { error "Unexpected PDN event" }

        set block [ord::get_db_block]
        set inst [$block findInst engine.u_program_store.u_sram]
        if {[$block getDbUnitsPerMicron] != 1000 || ![$inst isFixed] || [$inst getOrient] ne "MX" ||
            [[$inst getMaster] getName] ne "RM_IHPSG13_2P_64x32_c2" ||
            [rectangle [$inst getBBox]] ne {403680 40000 1106510 114870}} {
            error "Unexpected Zona SRAM placement or DBU scale"
        }

        set edits {}
        set seen_cuts {}
        foreach rail {VPWR VGND} {
            set net [$block findNet $rail]
            set wire [only [$net getSWires] "$rail special wire"]
            set port [only [$net getBTerms] "$rail boundary terminal"]
            set pin [only [$port getBPins] "$rail boundary pin"]
            set wires {}
            set boxes {}
            foreach shape [$wire getWires] {
                if {![$shape isVia] && [[$shape getTechLayer] getName] eq "Metal4" &&
                    [$shape getWireShapeType] eq "STRIPE"} {
                    set rect [rectangle $shape]
                    if {[dict exists $wires $rect]} { error "Duplicate $rail stripe" }
                    dict set wires $rect $shape
                }
            }
            foreach box [$pin getBoxes] {
                if {[[$box getTechLayer] getName] eq "Metal4"} {
                    set rect [rectangle $box]
                    if {[dict exists $boxes $rect]} { error "Duplicate $rail pin rectangle" }
                    dict set boxes $rect $box
                }
            }

            foreach center [set ::${rail}_centers] {
                if {$center <= 403680 || $center >= 1106510} { continue }
                set left [expr {$center - 1050}]
                set right [expr {$center + 1050}]
                set lower [list $left 3560 $right 39520]
                set upper [list $left 115350 $right 707080]
                set full [list $left 3560 $right 707080]
                set low_wire [dict get $wires $lower]
                set high_wire [dict get $wires $upper]
                set low_pin [dict get $boxes $lower]
                set high_pin [dict get $boxes $upper]
                if {[$low_wire getDirection] ne [$high_wire getDirection] ||
                    [$low_wire getLayerMask] != [$high_wire getLayerMask] ||
                    [dict exists $wires $full] || [dict exists $boxes $full]} {
                    error "Unexpected stripe payload for $rail at $center"
                }
                set spans [list $full]
                if {$rail eq "VPWR" && $center in $cut_centers} {
                    if {$center in $seen_cuts} { error "Duplicate VPWR cut center $center" }
                    lappend seen_cuts $center
                    set spans [split_stripe $full 61475 67810]
                    foreach rect $spans {
                        if {[dict exists $wires $rect] || [dict exists $boxes $rect]} {
                            error "Existing projected VPWR geometry at $center"
                        }
                    }
                }
                lappend edits [list $wire $pin $low_wire $high_wire $low_pin $high_pin $spans]
            }
        }
        if {[llength $edits] != 25 || [lsort -integer $seen_cuts] ne $cut_centers} {
            error "Unexpected count of Zona stripe pairs or VPWR gap centers"
        }

        foreach edit $edits {
            lassign $edit wire pin low_wire high_wire low_pin high_pin spans
            set layer [$low_wire getTechLayer]
            foreach rect $spans {
                set shape [odb::dbSBox_create $wire $layer {*}$rect STRIPE [$low_wire getDirection]]
                $shape setLayerMask [$low_wire getLayerMask]
            }
            if {[llength $spans] == 1} {
                odb::dbBox_create $pin $layer {*}[lindex $spans 0]
            }
            odb::dbSBox_destroy $high_wire
            odb::dbSBox_destroy $low_wire
            odb::dbBox_destroy $high_pin
            odb::dbBox_destroy $low_pin
        }
        puts "ZONA_PDN stitched=[llength $edits] cuts=[llength $seen_cuts]"
    }
}

trace add execution pdngen leave ::zona_pdn::finish
