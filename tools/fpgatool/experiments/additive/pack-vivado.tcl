# Pack a routed checkpoint without modifying it or any existing bitstream.
# The receipt is emitted only after successful native packing of the exact input.
if {[version -short] ne "2024.2" || $argc != 1} { error "Expected Vivado 2024.2 and a checkpoint" }
set checkpoint [file normalize [lindex $argv 0]]
set reference packing-reference.bit
set receipt packing.tsv
foreach path [list $reference $receipt] {
    if {[file exists $path]} { error "Packing output already exists: $path" }
}
set before [lindex [exec sha256sum $checkpoint] 0]
open_checkpoint $checkpoint
write_bitstream $reference
if {$before ne [lindex [exec sha256sum $checkpoint] 0]} { error "Checkpoint changed during packing" }
set output_hash [lindex [exec sha256sum $reference] 0]
set fp [open $receipt {WRONLY CREAT EXCL}]
puts $fp "vivado_version\t[version -short]"
puts $fp "checkpoint_sha256\t$before"
puts $fp "bitstream_sha256\t$output_hash"
close $fp
