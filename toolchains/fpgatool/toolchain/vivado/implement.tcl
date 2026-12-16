# Run in a fresh attempt directory with staged, ordered PipelineC VHDL.
proc phase {name body} {
    set start [clock milliseconds]
    set status [catch {uplevel 1 $body} message details]
    set stream [open phases.tsv a]
    puts $stream "$name\t$status\t[expr {[clock milliseconds] - $start}]"
    close $stream
    if {$status} { return -options $details $message }
}

proc implement {stage} {
    set part xc7a35tcpg236-1
    if {[version -short] ne "2024.2" || [llength [get_parts -quiet $part]] != 1} {
        error "Vivado 2024.2 and $part are required"
    }
    set_param general.maxThreads 4
    set stream [open version.txt w]
    puts $stream [version]
    close $stream
    if {$stage eq "all" || $stage eq "map"} {
    phase synthesize {
        read_vhdl -vhdl2008 [lsort [glob hdl-*.vhd]]
        read_xdc blink.xdc
        synth_design -top top -part $part
        write_checkpoint synth.dcp
    }
    phase constraints {
        if {[llength [get_ports]] != 29 || [llength [get_clocks]] != 1} {
            error "Basys 3 indicator profile requires 29 ports and one clock"
        }
        set clk [get_clocks -of_objects [get_ports clk_100p0]]
        if {[llength $clk] != 1 || [get_property PERIOD $clk] != 10.0} {
            error "missing 100 MHz oscillator constraint"
        }
        foreach port [get_ports] {
            if {[get_property PACKAGE_PIN $port] eq "" || [get_property IOSTANDARD $port] ne "LVCMOS33"} {
                error "missing pin or electrical constraint for $port"
            }
        }
        report_clocks -file clocks.rpt
    }
    }
    if {$stage eq "map"} { return }
    if {$stage eq "route"} { open_checkpoint /synthesized.dcp }
    phase optimize { opt_design; write_checkpoint opt.dcp }
    phase place { place_design; write_checkpoint placed.dcp }
    phase route { route_design; write_checkpoint routed.dcp }
    phase report {
        report_io -file pins.rpt
        report_route_status -file route.rpt
        report_utilization -file utilization.rpt
        report_timing_summary -delay_type min_max -report_unconstrained -file timing.rpt
        check_timing -verbose -file coverage.rpt
        report_drc -file drc.rpt
        set stream [open drc.tsv w]
        foreach violation [get_drc_violations -quiet] {
            puts $stream "[get_property SEVERITY $violation]\t$violation"
        }
        close $stream
        foreach violation [get_drc_violations -quiet] {
            if {[get_property SEVERITY $violation] in {Error {Critical Warning}}} { error "Blocking DRC: $violation" }
        }
        set stream [open timing.tsv w]
        puts $stream "routed\t[report_route_status -boolean_check ROUTED_FULLY]"
        foreach delay {max min} {
            set paths [get_timing_paths -delay_type $delay -max_paths 1]
            if {[llength $paths] == 1} {
                puts $stream "$delay\t[get_property SLACK $paths]"
            }
        }
        close $stream
    }
}

set stage [expr {$argc == 0 ? "all" : [lindex $argv 0]}]
if {$stage ni {all map route}} { error "Unsupported implementation stage" }
if {[catch {implement $stage} message details]} {
    puts stderr [dict get $details -errorinfo]
    exit 1
}
exit 0
