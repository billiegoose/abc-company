# Run from a fresh attempt directory with -tclargs /absolute/path/to/fixture.
if {[version -short] ne "2024.2"} { error "Vivado 2024.2 required" }
if {$argc < 1 || $argc > 2} { error "Expected fixture directory and optional mode" }
set fixture [file normalize [lindex $argv 0]]
set mode [lindex $argv 1]
set part xc7a35tcpg236-1
set_param general.maxThreads 1
set version_file version.txt
if {$mode ne ""} { set version_file $mode-version.txt }
set fp [open $version_file {WRONLY CREAT EXCL}]
puts $fp [version]
close $fp

proc physical_inventory {path} {
    set fp [open $path w]
    foreach cell [lsort [get_cells -hier -filter {IS_PRIMITIVE && LOC != ""}]] {
        puts $fp [join [list cell $cell {*}[lmap field {
            REF_NAME LOC BEL IS_LOC_FIXED IS_BEL_FIXED
        } {get_property $field $cell}]] "\t"]
    }
    foreach net [lsort [get_nets -hier -top_net_of_hierarchical_group -filter {ROUTE_STATUS == ROUTED}]] {
        puts $fp [join [list net $net [get_property IS_ROUTE_FIXED $net] \
            [lsort [get_nodes -quiet -of_objects $net]] \
            [lsort [get_pips -quiet -of_objects $net]] \
            [lsort [get_pins -quiet -leaf -of_objects $net]]] "\t"]
    }
    close $fp
}

switch -- $mode {
    "" { set tops {a ab abc} }
    pin-conflict - incremental { set tops {ab} }
    partitioned { set tops {abc} }
    lock-replay {
        open_checkpoint a/routed.dcp
        lock_design -level routing
        physical_inventory locked-before.tsv
        write_checkpoint locked-a.dcp
        close_design
        open_checkpoint locked-a.dcp
        physical_inventory locked-reopened.tsv
        report_route_status -file locked-route.rpt
        exit
    }
    default { error "Unknown experiment mode: $mode" }
}

foreach top $tops {
    set output $top
    if {$mode ne ""} { set output $mode }
    if {[file exists $output]} { error "Attempt directory already contains $output" }
    file mkdir $output
    create_project -in_memory -part $part
    read_verilog [file join $fixture layers.v]
    foreach layer [split $top ""] {
        set xdc ${layer}.xdc
        if {$mode eq "pin-conflict" && $layer eq "b"} { set xdc conflict.xdc }
        read_xdc [file join $fixture $xdc]
    }
    synth_design -top $top -part $part -flatten_hierarchy none
    opt_design
    if {$mode eq "incremental"} {
        read_checkpoint -incremental a/routed.dcp
    }
    if {$mode eq "partitioned"} {
        foreach layer {a b c} range {
            SLICE_X0Y4:SLICE_X1Y5 SLICE_X0Y14:SLICE_X1Y15 SLICE_X0Y24:SLICE_X1Y25
        } {
            create_pblock owned_$layer
            set block [get_pblocks owned_$layer]
            add_cells_to_pblock $block [get_cells u_$layer]
            resize_pblock $block -add $range
            set_property IS_SOFT FALSE $block
            set_property EXCLUDE_PLACEMENT TRUE $block
        }
    }
    place_design
    route_design
    report_io -file $output/pins.rpt
    report_route_status -file $output/route.rpt
    report_timing_summary -delay_type min_max -report_unconstrained -file $output/timing.rpt
    report_drc -file $output/drc.rpt
    if {![report_route_status -boolean_check ROUTED_FULLY]} {
        error "$top incomplete route"
    }
    set pins {clk W5 a_out U16}
    if {$top ne "a"} { lappend pins b_out [expr {$mode eq "pin-conflict" ? "U16" : "E19"}] }
    if {$top eq "abc"} { lappend pins c_out U19 }
    foreach {port expected} $pins {
        set actual [get_property PACKAGE_PIN [get_ports $port]]
        if {$actual ne $expected} { error "$port requires package pin $expected, got '$actual'" }
    }
    if {$mode eq "pin-conflict"} { error "Expected Vivado to reject conflicting U16 constraints" }
    if {$mode eq "incremental"} { report_incremental_reuse -file $output/reuse.rpt }
    physical_inventory $output/physical.tsv
    write_checkpoint $output/routed.dcp
    close_project
}
