# Minimal offline software probe; no hardware manager or bitstream programming.
proc probe {} {
    set part xc7a35tcpg236-1
    if {[version -short] ne "2024.2" || [llength [get_parts -quiet $part]] != 1} {
        error "unexpected release or missing Artix-7 device"
    }
    puts "IDENTITY_RELEASE [version -short]"
    puts [version]
    puts "IDENTITY_PART [get_property NAME [get_parts $part]]"
    set_param general.maxThreads 4
    set fd [open probe.v w]
    puts $fd {module probe(input wire a, b, output wire y); assign y = a ^ b; endmodule}
    close $fd
    read_verilog probe.v
    synth_design -top probe -part $part
    if {[llength [get_cells -filter {REF_NAME == LUT2}]] != 1} {
        error "unexpected synthesis result"
    }
    puts IDENTITY_PASS
}
if {[catch {probe} message details]} {
    puts stderr [dict get $details -errorinfo]
    exit 1
}
exit 0
