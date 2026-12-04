# Export the fixture's physical evidence from existing routed DCPs.
if {[version -short] ne "2024.2" || $argc < 1} {
    error "Expected Vivado 2024.2 and one or more checkpoint paths"
}
set_param general.maxThreads 1
source [file join [file dirname [info script]] vivado-inventory.tcl]
foreach checkpoint $argv {
    open_checkpoint $checkpoint
    set out [file rootname [file tail $checkpoint]].physical.tsv
    if {[file exists $out]} { error "$out already exists" }
    physical_inventory $out
    close_design
}
