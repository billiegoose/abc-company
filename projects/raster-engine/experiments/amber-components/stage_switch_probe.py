"""Attach the two-name diagnostic controller to the staged production top.

Keep one file reader, one immutable open handle, one production decoder,
one production lease and one set of writable scene memories. No changes to
production source files or the production file bus.
"""


def stage_switch_probe(source, file_bus_source):
    bus = file_bus_source.read_text()
    old = '                  pause: uint1_t) -> file_bus_t:'
    assert bus.count(old) == 1
    bus = bus.replace(old, '                  pause: uint1_t, alternate: uint1_t) -> file_bus_t:')
    old = '        if cycle_owner == SCENE:\n            selected = 1\n        response = reader('
    assert bus.count(old) == 1
    bus = bus.replace(old, '        if cycle_owner == SCENE:\n            selected = uint2_t(~alternate)\n        response = reader(')
    destination = source.with_name('switch_file_bus.py')
    compile(bus, str(destination), 'exec')
    destination.write_text(bus)
    text = source.read_text()

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, old
        text = text.replace(old, new)

    replace('from hardware.file_bus import make_file_arbiter, file_command_t, file_port_t',
        'from fpga.switch_file_bus import make_file_arbiter\n'
        'from hardware.file_bus import file_command_t, file_port_t')
    # Keep the command/response types from the shared production interface.
    old = 'from hardware.mini_filesystem import make_file_reader_bank, file_read_t, uint128_t'
    assert bus.count(old) == 1
    start = bus.index('FILESYSTEM = 0')
    end = bus.index('@hw_func\ndef idle_file()', start)
    bus = bus[:start] + 'from hardware.file_bus import FILESYSTEM, FONT, SCENE, OPEN, READ, ABORT, file_command_t, file_port_t, file_bus_t\n\n\n' + bus[end:]
    compile(bus, str(destination), 'exec')
    destination.write_text(bus)
    replace('from fpga.moving_scene_lease import scene_lease',
        'from fpga.moving_scene_lease import scene_lease\n'
        'from fpga.scene_switch_probe import make_scene_switch\n'
        'from hardware.buttons import make_button\n'
        'import fpgatool_board.basys3.buttons as buttons\n'
        'import fpgatool_board.basys3.leds as leds\n\n'
        '_switch = make_scene_switch()\n'
        '_button = make_button(DEBOUNCE_CYCLES=1485000, REPEAT_DELAY_CYCLES=37125000, REPEAT_INTERVAL_CYCLES=5568750)')
    replace('_bus = make_file_arbiter(scene_name=FILENAME)',
        "_bus = make_file_arbiter(font_name='rounded-alternate.bin', scene_name=FILENAME)")
    replace('    lease = scene_lease(assets.ready, uint32_t(0), pixel_ack)', '''    previous_held: Reg[uint1_t] = 0
    previous_permit: Reg[uint1_t] = 0
    previous_busy: Reg[uint1_t] = 1
    previous_done: Reg[uint1_t] = 0
    visible: uint1_t = synchronize_bit(published)
    fault: uint1_t = synchronize_bit(pixel_fault)
    ack: uint1_t = synchronize_bit(pixel_ack)
    writes: uint5_t = concat(assets.curve_write, assets.codepoint_write,
        assets.text_write, assets.edge_write, assets.palette_write)
    button = _button(buttons.BTNC)
    probe = _switch(button.pressed, board_live_flash.pause, previous_busy,
        previous_done, assets.ready, previous_held, previous_permit,
        visible, ack, writes, assets.error | fault | render_fault)
    lease = scene_lease(assets.ready, uint32_t(0), pixel_ack)
    previous_held = lease.held
    previous_permit = lease.permit''')
    replace('load_rounded_scene(file_port, board_live_flash.reload_request,\n        board_live_flash.clear_error,',
        'load_rounded_scene(file_port, probe.reload,\n        uint1_t(0),')
    replace('        scene.command, board_live_flash.pause)\n    file_port = bus.scene',
        '        scene.command, board_live_flash.pause, probe.selection)\n    previous_busy = scene.busy | bus.busy\n    previous_done = scene.done\n    file_port = bus.scene')
    replace('    visible: uint1_t = synchronize_bit(published)\n    fault: uint1_t = synchronize_bit(pixel_fault)\n    error:', '    error:')
    replace('    if board_live_flash.reload_request:', '    if probe.reload:')
    replace('choose_rounded_fault(scene.error & scene.done & reload_seen,',
        'choose_rounded_fault(scene.error & scene.done,')
    replace('    display_pins = fault_reporter(code != 0, code)', '''    if (code == 0) & probe.failed:
        code = 0x1008
    display_pins = fault_reporter(code != 0, code)
    leds.LD0 = probe.completed[0]
    leds.LD1 = probe.completed[1]
    leds.LD2 = probe.completed[2]
    leds.LD3 = probe.completed[3]
    leds.LD4 = probe.completed[4]
    leds.LD5 = probe.completed[5]
    leds.LD6 = probe.completed[6]
    leds.LD7 = probe.completed[7]
    leds.LD8 = button.level
    leds.LD9 = probe.switching
    leds.LD10 = visible
    leds.LD11 = lease.permit
    leds.LD12 = lease.held
    leds.LD13 = probe.selection
    leds.LD14 = probe.failed
    leds.LD15 = probe.automatic_done & (~probe.failed)''')
    # Diagnostic mode is read-only with respect to the host. Advertise busy
    # continuously so BEGIN cannot acquire flash, and never acknowledge a
    # host reload as if it had been performed by the local controller.
    replace('application = register_status(live_flash_application_t(ready=visible, busy=busy,\n        quiescent=observe_quiescent(bus.flash, ~busy, board_live_flash.pause),\n        done=done, error=error), board_live_flash.reload_request)',
        'application = register_status(live_flash_application_t(ready=visible, busy=1,\n        quiescent=0, done=0, error=error | probe.failed), board_live_flash.reload_request)')
    compile(text, str(source), 'exec')
    source.write_text(text)
