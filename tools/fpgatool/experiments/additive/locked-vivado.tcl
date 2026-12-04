# Run in a conventional reference directory with -tclargs /fixture locked|attach-edit|scoped.
if {[version -short] ne "2024.2" || $argc != 2} { error "Expected Vivado 2024.2, fixture and mode" }
lassign $argv fixture mode
set_param general.maxThreads 1
source [file join $fixture vivado-inventory.tcl]

proc net_at {pin} {
    set net [lsearch -all -inline -not -glob \
        [get_nets -segments -of_objects [get_pins $pin]] "*/*"]
    if {[llength $net] != 1} { error "Expected one net at $pin, got '$net'" }
    return $net
}

proc connect_attachment {driver sinks allow_edit} {
    set net [net_at $driver]
    set temporary [list]
    if {$allow_edit} {
        foreach segment [get_nets -segments -of_objects [get_pins $driver]] {
            if {[get_property DONT_TOUCH $segment] eq "1"} {
                lappend temporary $segment
            }
        }
    }
    if {[llength $temporary]} { set_property DONT_TOUCH FALSE $temporary }
    try {
        connect_net -net $net -objects [get_pins $sinks]
    } finally {
        if {[llength $temporary]} { set_property DONT_TOUCH TRUE $temporary }
    }
    check_attachment $driver $sinks
}

proc check_attachment {driver sinks} {
    set net [net_at $driver]
    foreach sink $sinks {
        set actual [get_nets -quiet -of_objects [get_pins $sink]]
        if {$actual ne $net} { error "$sink requires $driver ($net); got '$actual'" }
    }
}

proc wire {name pins {ports {}}} {
    create_net $name
    connect_net -net [get_nets $name] -objects [concat [get_pins $pins] $ports]
}

proc evidence {directory} {
    physical_inventory $directory/physical.tsv
    set out [open $directory/cell-configuration.tsv w]
    foreach cell [lsort [get_cells -hier -filter {IS_PRIMITIVE && LOC != ""}]] {
        set configuration [list]
        foreach property [lsort [list_property $cell]] {
            if {[regexp {^(INIT|IS_.*INVERTED|LOCK_PINS)} $property]} {
                lappend configuration $property [get_property $property $cell]
            }
        }
        set pins [list]
        foreach pin [lsort [get_pins -of_objects $cell]] {
            lappend pins $pin [lsort [get_bel_pins -quiet -of_objects $pin]]
        }
        puts $out [join [list $cell $configuration $pins] "\t"]
    }
    close $out
    write_xdc -force $directory/effective.xdc
}

proc add_layer {layer previous package allow_edit} {
    create_port -direction OUT ${layer}_out
    set port [get_ports ${layer}_out]
    set_property -dict [list PACKAGE_PIN $package IOSTANDARD LVCMOS33] $port
    foreach {kind name} {FDRE capture FDRE launch LUT1 invert OBUF observe VCC one GND zero} {
        create_cell -reference $kind ${layer}_$name
    }
    set_property INIT 1'b0 [get_cells [list ${layer}_capture ${layer}_launch]]
    set_property INIT 2'b01 [get_cells ${layer}_invert]
    connect_attachment clk_IBUF_BUFG_inst/O [list ${layer}_capture/C ${layer}_launch/C] $allow_edit
    connect_attachment $previous/Q ${layer}_capture/D $allow_edit
    wire ${layer}_ce [list ${layer}_one/P ${layer}_capture/CE ${layer}_launch/CE]
    wire ${layer}_reset [list ${layer}_zero/G ${layer}_capture/R ${layer}_launch/R]
    wire ${layer}_sampled [list ${layer}_capture/Q ${layer}_invert/I0]
    wire ${layer}_inverted [list ${layer}_invert/O ${layer}_launch/D]
    wire ${layer}_observed [list ${layer}_launch/Q ${layer}_observe/I]
    wire ${layer}_pad [list ${layer}_observe/O] $port
}

switch -- $mode {
    locked - attach-edit {
        foreach {prefix layer previous package} {ab b u_a/data_out_reg E19 abc c b_launch U19} {
            set start [clock milliseconds]
            set directory $mode-$prefix
            if {[file exists $directory]} { error "Attempt directory already contains $directory" }
            file mkdir $directory
            if {$prefix eq "ab"} { set parent a/routed.dcp } else { set parent $mode-ab/routed.dcp }
            set status [catch {
                open_checkpoint $parent
                lock_design -level routing
                evidence $directory
                add_layer $layer $previous $package [expr {$mode eq "attach-edit"}]
                report_route_status -file $directory/before-route.rpt
                place_design
                route_design
                report_route_status -file $directory/route.rpt
                report_timing_summary -delay_type min_max -report_unconstrained -file $directory/timing.rpt
                report_drc -file $directory/drc.rpt
                report_utilization -file $directory/utilization.rpt
                if {![report_route_status -boolean_check ROUTED_FULLY]} { error "Incomplete combined route" }
                file mkdir $directory/combined
                evidence $directory/combined
                check_attachment clk_IBUF_BUFG_inst/O [list ${layer}_capture/C ${layer}_launch/C]
                check_attachment $previous/Q ${layer}_capture/D
                write_checkpoint $directory/routed.dcp
            } problem]
            set report [open $directory/result.tsv w]
            puts $report [join [list $parent [expr {[clock milliseconds] - $start}] $status \
                [string map [list "\n" " " "\t" " "] $problem]] "\t"]
            close $report
            if {$status} { error $problem }
            close_design
        }
    }
    scoped {
        open_checkpoint a/routed.dcp
        lock_design -level routing
        write_checkpoint -cell u_a scoped-a.dcp
        close_design
        open_checkpoint ab/routed.dcp
        update_design -cell u_a -black_box
        read_checkpoint -cell u_a scoped-a.dcp
        physical_inventory scoped-import.tsv
        report_route_status -file scoped-route.rpt
        write_checkpoint scoped-ab.dcp
    }
    default { error "Unknown mode $mode" }
}
