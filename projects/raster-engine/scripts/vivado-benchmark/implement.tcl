# Benchmark-only implementation. Preserve evidence even when timing fails.
proc phase {name body} {
    set start [clock milliseconds]
    set status [catch {uplevel 1 $body} message details]
    set elapsed [expr {[clock milliseconds] - $start}]
    set peak unavailable
    if {[file readable /sys/fs/cgroup/memory.peak]} {
        set source [open /sys/fs/cgroup/memory.peak r]
        set peak [string trim [read $source]]
        close $source
    }
    set stream [open phases.tsv a]
    puts $stream "$name\t$status\t$elapsed\t$peak"
    close $stream
    if {$status} { return -options $details $message }
}

proc one {objects description} {
    if {[llength $objects] != 1} { error "expected one $description, got [llength $objects]" }
    return [lindex $objects 0]
}

proc clock_pin {cell pin} {
    return [one [get_pins -of_objects $cell -filter "REF_PIN_NAME == $pin"] "$cell $pin pin"]
}

proc board_constraints {} {
    set expected {clk_100p0 AN0 AN1 AN2 AN3 CA CB CC CD CE CF CG DP VGA_HS VGA_VS
                  QspiDQ0 QspiDQ1 QspiDQ2 QspiDQ3 QspiCSn}
    foreach color {R G B} {
        foreach channel {0 1 2 3} { lappend expected VGA_${color}$channel }
    }
    set source [open board.xdc r]
    set settings {}
    while {[gets $source line] >= 0} {
        if {[regexp {^set_property (LOC|IOSTANDARD|PULLUP) (\w+) \[get_ports (\w+)\]$} $line -> property value name]} {
            dict set settings $name $property $value
        }
    }
    close $source
    set actual {}
    foreach port [get_ports] {
        set name [regsub {\[0\]$} [get_property NAME $port] {}]
        lappend actual $name
        if {$name ni $expected} { error "unexpected raster port $name" }
        set_property PACKAGE_PIN [dict get $settings $name LOC] $port
        set_property IOSTANDARD [dict get $settings $name IOSTANDARD] $port
        if {[dict exists $settings $name PULLUP]} { set_property PULLTYPE PULLUP $port }
    }
    if {[lsort $actual] ne [lsort $expected]} { error "incomplete raster port inventory" }
}

proc raster_clocks {} {
    set spi [one [get_cells -hierarchical -filter {REF_NAME == BSCANE2 && NAME =~ *bscan_spi}] "USER1 BSCAN"]
    set mailbox [one [get_cells -hierarchical -filter {REF_NAME == BSCANE2 && NAME =~ *bscan_control}] "USER2 BSCAN"]
    foreach {name cell pin} [list spi_drck $spi DRCK jtag_drck $mailbox DRCK jtag_update $mailbox UPDATE] {
        create_clock -name $name -period 83.333333 [clock_pin $cell $pin]
    }
    set mmcm [one [get_cells -hierarchical -filter {REF_NAME == MMCME2_ADV && NAME =~ *second_mmcm}] "second MMCM"]
    set clocks [dict create board [one [get_clocks board] "oscillator clock"]]
    foreach {name pin period} {pixel CLKOUT0 6.734006734 renderer CLKOUT1 13.468013468} {
        set clock [one [get_clocks -of_objects [clock_pin $mmcm $pin]] "$name generated clock"]
        if {abs([get_property PERIOD $clock] - $period) > 0.002} {
            error "unexpected $name clock period"
        }
        dict set clocks $name $clock
    }
    foreach name {spi_drck jtag_drck jtag_update} {
        dict set clocks $name [one [get_clocks $name] "$name clock"]
    }
    return $clocks
}

proc implementation {} {
    set part xc7a35tcpg236-1
    if {[version -short] ne "2024.2" || [llength [get_parts -quiet $part]] != 1} {
        error "Vivado 2024.2 and $part are required"
    }
    source settings.tcl
    set_param general.maxThreads $synthesis_threads
    set stream [open version.txt w]
    puts $stream [version]
    close $stream
    phase read-rtl {
        read_vhdl -vhdl2008 [lsort [glob hdl-*.vhd]]
        read_xdc clocks.xdc
    }
    phase synthesize { synth_design -top top -part $part -flatten_hierarchy $flatten_hierarchy }
    set_param general.maxThreads 4
    phase synth-report {
        report_utilization -file synth-utilization.rpt
        write_checkpoint synth.dcp
    }
    phase constraints {
        board_constraints
        set clocks [raster_clocks]
        report_clocks -file clocks.rpt
    }
    phase optimize { opt_design }
    phase place { place_design }
    phase route { route_design }
    phase checkpoint { write_checkpoint routed.dcp }
    phase report {
        report_io -file pins.rpt
        report_route_status -file route.rpt
        report_utilization -file utilization.rpt
        report_utilization -hierarchical -file hierarchy.rpt
        report_timing_summary -delay_type min_max -report_unconstrained -file timing.rpt
        check_timing -verbose -file coverage.rpt
        report_clock_interaction -file clock-interaction.rpt
        report_drc -file drc.rpt

        set stream [open clock-slack.tsv w]
        puts $stream "role\tclock\tperiod_ns\tintra_clock_setup_ns\tintra_clock_hold_ns"
        dict for {name clock} $clocks {
            set fields [list $name $clock [get_property PERIOD $clock]]
            foreach delay {max min} {
                set paths [get_timing_paths -from $clock -to $clock -delay_type $delay -max_paths 1]
                lappend fields [expr {[llength $paths] == 1 ? [get_property SLACK $paths] : "no_paths"}]
            }
            puts $stream [join $fields "\t"]
        }
        close $stream
        set stream [open memories.tsv w]
        puts $stream "name\ttype\tread_a\tread_b\twrite_a\twrite_b"
        foreach cell [get_cells -hierarchical -filter {REF_NAME =~ RAMB*}] {
            set fields [list $cell [get_property REF_NAME $cell]]
            foreach prop {READ_WIDTH_A READ_WIDTH_B WRITE_WIDTH_A WRITE_WIDTH_B} {
                lappend fields [get_property $prop $cell]
            }
            puts $stream [join $fields "\t"]
        }
        close $stream
    }
    phase cdc-report { report_cdc -details -file cdc.rpt }
}

if {[catch {implementation} message details]} {
    puts stderr [dict get $details -errorinfo]
    exit 1
}
exit 0
