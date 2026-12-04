# Export native clock-enable connectivity from a retained, routed checkpoint.
if {[version -short] ne "2024.2" || $argc != 2} { error "Expected Vivado 2024.2, checkpoint and output TSV" }
lassign $argv checkpoint output
set_param general.maxThreads 1
open_checkpoint $checkpoint
set fp [open $output {WRONLY CREAT EXCL}]
puts $fp [join [list checkpoint_sha256 [lindex [exec sha256sum $checkpoint] 0]] "\t"]
foreach pin [lsort [get_pins -quiet -hier -filter {REF_PIN_NAME == CE && DIRECTION == IN}]] {
    set cell [get_cells -of_objects $pin]
    set site [get_sites -of_objects $cell]
    set net [get_nets -quiet -top_net_of_hierarchical_group -of_objects $pin]
    if {[llength $net] != 1} { error "Expected one net at $pin, got '$net'" }
    set type [get_property TYPE $net]
    if {$type ni {POWER GROUND}} { continue }
    set fabric [get_site_pins -quiet -of_objects $site -filter {NAME =~ "*/CE"}]
    puts $fp [join [list pin $pin $net $type $site \
        [get_bel_pins -quiet -of_objects $pin] [get_nodes -quiet -of_objects $pin] \
        $fabric [get_nodes -quiet -of_objects $fabric] \
        [lsort [get_nodes -quiet -of_objects $net]] [lsort [get_pips -quiet -of_objects $net]]] "\t"]
    foreach pip [get_site_pips -quiet -of_objects $site -filter {IS_USED && NAME =~ "*CEUSEDMUX:*"}] {
        puts $fp [join [list mux $pin $pip [get_property FROM_PIN $pip] [get_property TO_PIN $pip]] "\t"]
    }
}
close $fp
