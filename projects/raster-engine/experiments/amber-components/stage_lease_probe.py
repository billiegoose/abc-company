"""Attach the autonomous qualification controller to a staged production top."""


def stage_lease_probe(source):
    text = source.read_text()
    assert 'load_rounded_scene(file_port, uint1_t(0),\n        uint1_t(0),' in text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, old
        text = text.replace(old, new)

    replace('from fpga.moving_scene_lease import scene_lease',
        'from fpga.moving_scene_lease import scene_lease\n'
        'from fpga.lease_cycle_probe import make_lease_probe\n'
        'import fpgatool_board.basys3.leds as leds\n\n'
        '_lease_probe = make_lease_probe()')
    replace('    lease = scene_lease(assets.ready, uint32_t(0), pixel_ack)', '''    previous_held: Reg[uint1_t] = 0
    previous_permit: Reg[uint1_t] = 0
    visible: uint1_t = synchronize_bit(published)
    fault: uint1_t = synchronize_bit(pixel_fault)
    ack: uint1_t = synchronize_bit(pixel_ack)
    writes: uint1_t = assets.palette_write | assets.edge_write | assets.text_write | assets.codepoint_write | assets.curve_write
    probe = _lease_probe(assets.ready, previous_held, previous_permit,
        visible, ack, writes, assets.error | fault | render_fault)
    lease = scene_lease(assets.ready & probe.want, uint32_t(0), pixel_ack)
    previous_held = lease.held
    previous_permit = lease.permit''')
    replace('    visible: uint1_t = synchronize_bit(published)\n    fault: uint1_t = synchronize_bit(pixel_fault)\n    error:', '    error:')
    replace('choose_rounded_fault(scene.error & scene.done & reload_seen,',
        'choose_rounded_fault(scene.error & scene.done,')
    replace('    display_pins = fault_reporter(code != 0, code)', '''    if (code == 0) & probe.failed:
        code = 0x1007
    display_pins = fault_reporter(code != 0, code)
    leds.LD0 = probe.cycles[0]
    leds.LD1 = probe.cycles[1]
    leds.LD2 = probe.cycles[2]
    leds.LD3 = probe.cycles[3]
    leds.LD4 = probe.cycles[4]
    leds.LD5 = uint1_t(0)
    leds.LD6 = uint1_t(0)
    leds.LD7 = uint1_t(0)
    leds.LD8 = uint1_t(0)
    leds.LD9 = uint1_t(0)
    leds.LD10 = visible
    leds.LD11 = lease.permit
    leds.LD12 = lease.held
    leds.LD13 = probe.want
    leds.LD14 = probe.failed
    leds.LD15 = probe.passed''')
    compile(text, str(source), 'exec')
    source.write_text(text)
