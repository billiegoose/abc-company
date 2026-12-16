# Synthesize A alone with physical constraints taken from the published plan.
# The planning checkpoint is queried for constraints and closed before synthesis.
if {[version -short] ne "2024.2" || $argc != 2} { error "Expected Vivado 2024.2, fixture, and planning checkpoint" }
lassign $argv fixture plan
set_param general.maxThreads 1
source [file join $fixture vivado-inventory.tcl]
set start [clock milliseconds]
open_checkpoint $plan
set placements {}
foreach cell [get_cells -hier -filter {IS_PRIMITIVE && LOC != "" && REF_NAME != IBUF && REF_NAME != OBUF}] {
    lappend placements [get_property NAME $cell] [get_property LOC $cell] \
        [lindex [split [get_property BEL $cell] .] end]
}
set routes {}
foreach name {a_out_OBUF clk_IBUF_BUFG} {
    lappend routes $name [get_property ROUTE [get_nets $name]]
}
close_design
set planning_ms [expr {[clock milliseconds] - $start}]
set start [clock milliseconds]
set out prepared-a
if {[file exists $out]} { error "Attempt directory already contains $out" }
file mkdir $out
create_project -in_memory -part xc7a35tcpg236-1
read_verilog [file join $fixture layers.v]
read_xdc [file join $fixture a.xdc]
synth_design -top a -flatten_hierarchy none
opt_design
foreach {layer range} {
    a SLICE_X0Y4:SLICE_X1Y5 b SLICE_X0Y14:SLICE_X1Y15 c SLICE_X0Y24:SLICE_X1Y25
} {
    create_pblock owned_$layer
    set block [get_pblocks owned_$layer]
    resize_pblock $block -add $range
    set_property IS_SOFT FALSE $block
    set_property EXCLUDE_PLACEMENT TRUE $block
}
add_cells_to_pblock [get_pblocks owned_a] [get_cells u_a]
foreach {name loc bel} $placements {
    set cell [get_cells -quiet $name]
    if {[llength $cell] != 1} { error "A synthesis lacks planned cell $name" }
    set_property -dict [list LOC $loc BEL $bel] $cell
}
place_design
foreach {name route} $routes {
    puts [list APPLY_FIXED_ROUTE $name $route]
    set_property FIXED_ROUTE $route [get_nets $name]
}
route_design
report_route_status -file $out/route.rpt
report_timing_summary -delay_type min_max -report_unconstrained -file $out/timing.rpt
report_drc -file $out/drc.rpt
report_utilization -file $out/utilization.rpt
if {![report_route_status -boolean_check ROUTED_FULLY]} { error "Independent A is incomplete" }
physical_inventory $out/physical.tsv
write_checkpoint $out/routed.dcp
set fp [open $out/elapsed.tsv w]
puts $fp "plan_read_ms\t$planning_ms"
puts $fp "standalone_build_ms\t[expr {[clock milliseconds] - $start}]"
close $fp
