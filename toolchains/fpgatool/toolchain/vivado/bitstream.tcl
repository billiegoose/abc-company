# The host validates the routed checkpoint's timing evidence before invoking this.
set checkpoint [expr {$argc == 1 ? [lindex $argv 0] : "routed.dcp"}]
open_checkpoint $checkpoint
write_bitstream output.bit
