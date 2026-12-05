# Derive two routed parents from the reservation specimen, removing the
# reserved branches before any additive continuation can reopen a parent.
if {[version -short] ne "2024.2" || $argc != 1} { error "Expected the Vivado 2024.2 specimen DCP" }
source [file join [file dirname [info script]] vivado-inventory.tcl]
set_param general.maxThreads 1

proc remove_layer {layer} {
    set_property DONT_TOUCH FALSE [get_cells -hier -filter "NAME =~ u_$layer/* || NAME == u_$layer"]
    remove_cell [get_cells [list u_$layer ${layer}_out_OBUF_inst]]
    disconnect_net -net [get_nets ${layer}_out] -objects [get_ports ${layer}_out]
    remove_port [get_ports ${layer}_out]
    remove_net [get_nets [list ${layer}_out ${layer}_out_OBUF]]
}

proc route_templates {stream prefix nets} {
    foreach net $nets {
        puts $stream [join [list route $prefix $net [get_property ROUTE [get_nets $net]]] "\t"]
    }
}

set templates [open prebound-templates.tsv {WRONLY CREAT EXCL}]
open_checkpoint [lindex $argv 0]
physical_inventory specimen.tsv
foreach layer {b c} {
    foreach {suffix instance} {capture sampled_reg launch data_out_reg invert data_out_i_1} {
        set cell [get_cells u_$layer/$instance]
        puts $templates [join [list cell ${layer}_$suffix [get_property LOC $cell]             [get_property BEL $cell]] "\t"]
    }
}
route_templates $templates abc {b_out_OBUF clk_IBUF_BUFG}
foreach {layer prefix} {c ab b a} {
    if {[file exists prepared-$prefix]} { error "Prepared $prefix already exists" }
    file mkdir prepared-$prefix
    remove_layer $layer
    # Vivado owns the global clock routing. Ask it to clean the deleted
    # endpoints, then audit the native routes for the exact scheduled tap.
    route_design -preserve
    report_route_status -file prepared-$prefix/route.rpt
    if {![report_route_status -boolean_check ROUTED_FULLY]} {
        error "route_design -preserve left an incomplete prepared $prefix route"
    }
    physical_inventory prepared-$prefix/physical.tsv
    write_checkpoint prepared-$prefix/routed.dcp
    if {$prefix eq "ab"} {
        route_templates $templates ab {a_out_OBUF b_out_OBUF clk_IBUF_BUFG}
    }
}
close $templates
