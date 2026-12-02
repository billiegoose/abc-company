# Run from a fresh, admitted guest attempt directory. No hardware access.
set fixture [file dirname [file normalize [info script]]]
proc qualify {fixture} {
    set part xc7a35tcpg236-1
    set release [version -short]
    puts "VIVADO_SMOKE_VERSION $release"
    if {$release ne "2024.2"} { error "expected Vivado 2024.2, found $release" }
    set parts [get_parts -quiet $part]
    if {[llength $parts] != 1 || [get_property NAME $parts] ne $part} {
        error "required part unavailable: $part"
    }
    puts "VIVADO_SMOKE_PART $part"
    if {[file exists results]} { error "results already exists; use a fresh attempt" }
    file mkdir results
    set_param general.maxThreads 4
    read_verilog [file join $fixture primitives.v]
    read_xdc [file join $fixture blink.xdc]
    synth_design -top primitives -part $part
    foreach {kind pattern} {BRAM RAMB* DSP DSP48* MMCM MMCME2*} {
        set cells [get_cells -hierarchical -filter "REF_NAME =~ $pattern"]
        puts "VIVADO_PRIMITIVES $kind [llength $cells]"
        if {[llength $cells] == 0} { error "missing implemented primitive $kind" }
    }
    write_checkpoint results/synth.dcp
    opt_design
    place_design
    route_design
    report_route_status -file results/route_status.rpt
    if {![report_route_status -boolean_check ROUTED_FULLY]} {
        error "design is not fully routed"
    }
    report_clocks -file results/clocks.rpt
    report_utilization -file results/utilization.rpt
    report_timing_summary -delay_type min_max -report_unconstrained -file results/timing_summary.rpt
    report_drc -file results/drc.rpt
    write_checkpoint results/routed.dcp
    # Check the worst constrained setup and hold paths separately. An empty
    # path collection is not a passing timing result.
    foreach delay {max min} {
        set paths [get_timing_paths -delay_type $delay -max_paths 1]
        if {[llength $paths] != 1} { error "missing $delay timing path" }
        set slack [get_property SLACK $paths]
        if {![string is double -strict $slack] || $slack < 0} {
            error "invalid or negative $delay slack: $slack"
        }
        puts "VIVADO_SMOKE_SLACK $delay $slack"
    }
    # The default bitstream DRC must remain enabled; do not downgrade errors.
    write_bitstream results/primitives.bit
    if {![file exists results/primitives.bit] || [file size results/primitives.bit] == 0} {
        error "missing bitstream"
    }
    puts "VIVADO_SMOKE_PASS $part"
}
if {[catch {qualify $fixture} message details]} {
    puts stderr "VIVADO_SMOKE_FAIL: $message"
    puts stderr [dict get $details -errorinfo]
    exit 1
}
exit 0
