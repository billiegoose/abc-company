proc physical_inventory {path} {
    set fp [open $path w]
    puts $fp [join [list device [get_property PART [current_design]]] "\t"]
    foreach block [lsort [get_pblocks -quiet owned_*]] {
        set sites [lsort [get_sites -of_objects $block -filter {SITE_TYPE =~ SLICE*}]]
        puts $fp [join [list pblock $block [get_property IS_SOFT $block] \
            [get_property EXCLUDE_PLACEMENT $block] $sites] "\t"]
    }
    foreach port [lsort [get_ports]] {
        set pin [get_property PACKAGE_PIN $port]
        set sites [lsort [get_sites -quiet -of_objects [get_package_pins -quiet $pin]]]
        set net [get_nets -of_objects $port]
        set buffers [lsort [get_cells -of_objects [get_pins -leaf -of_objects $net]]]
        puts $fp [join [list port $port $pin [get_property IOSTANDARD $port] $sites $buffers] "\t"]
    }
    foreach cell [lsort [get_cells -hier -filter {IS_PRIMITIVE && LOC != ""}]] {
        puts $fp [join [list cell $cell {*}[lmap field {
            REF_NAME LOC BEL IS_LOC_FIXED IS_BEL_FIXED
        } {get_property $field $cell}]] "\t"]
    }
    foreach net [lsort [get_nets -hier -top_net_of_hierarchical_group -filter {ROUTE_STATUS == ROUTED}]] {
        set pips [lsort [get_pips -quiet -of_objects $net]]
        set pins [lsort [get_pins -quiet -leaf -of_objects $net]]
        puts $fp [join [list net $net [get_property IS_ROUTE_FIXED $net] \
            [lsort [get_nodes -quiet -of_objects $net]] \
            $pips $pins] "\t"]
        foreach pip $pips {
            puts $fp [join [list edge $pip [lsort [get_nodes -quiet -uphill -of_objects $pip]] \
                [lsort [get_nodes -quiet -downhill -of_objects $pip]]] "\t"]
        }
        foreach pin $pins {
            puts $fp [join [list pin $pin $net [get_property DIRECTION $pin] \
                [lsort [get_nodes -quiet -of_objects $pin]]] "\t"]
        }
    }
    close $fp
}
