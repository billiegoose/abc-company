"""Add isolated font staging and VBI publication to cold runtime firmware."""


def stage_hot_font(source):
    text = source.read_text()

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, old
        text = text.replace(old, new)

    replace('from fpga.scene_assets import load_shared_font', '''from fpga.scene_assets import load_shared_font
from fpga.font_ram_commit import commit_font_ram, font_commit_t, font_ram_response_t''')
    replace('_font = make_font_v2_rom(packed=True)', '''_font = make_font_v2_rom(packed=True)
_font_stage = make_font_v2_rom(packed=True)''')
    replace('font_repack_response: Wire[uint36_t]', '''font_repack_response: Wire[uint36_t]
font_commit: Wire[font_commit_t]
font_stage_response: Wire[font_ram_response_t]''')
    replace('    font_online: Reg[uint1_t] = 0', '''    font_dirty: Reg[uint1_t] = 1
    font_copy_granted: Reg[uint1_t] = 0
    font_commit_busy: Reg[uint1_t] = 0''')
    replace('board_live_flash.reload_request & (~font_online)', 'board_live_flash.reload_request & (~font_commit_busy)')
    replace('    font_online = boot.font.ready\n    font_config = boot.packed_config', '''    retire_safe: uint1_t = synchronize_bit(retire_window)
    copy_safe: uint1_t = synchronize_bit(copy_window)
    submit: uint1_t = boot.done & boot.font.ready & (~boot.font.error) & font_dirty
    active = commit_font_ram(submit, boot.packed_config, boot.font_layout,
        font_stage_response, retire_safe, font_copy_granted, board_live_flash.clear_error)
    font_commit = active
    font_commit_busy = active.busy | submit
    font_config = active.config
    if active.published:
        font_dirty = 0
    if boot.font.write_enable | boot.packing.write_enable:
        font_dirty = 1''')
    replace('    compatible: uint1_t = (assets.text_count == 0) | (assets.font_layout == boot.font_layout)\n    lease = scene_lease(assets.ready & boot.font.ready & compatible, uint32_t(0), pixel_ack)\n    retire_safe: uint1_t = synchronize_bit(retire_window)\n    copy_safe: uint1_t = synchronize_bit(copy_window)', '''    compatible: uint1_t = (assets.text_count == 0) | (assets.font_layout == active.layout)
    lease = scene_lease(assets.ready & active.ready & compatible & (~active.retiring), uint32_t(0), pixel_ack)
    font_copy_granted = (~lease.held) & copy_safe''')
    replace('(~lease.held) & copy_safe, boot.font_layout, retire_safe)', '(~lease.held) & copy_safe, active.layout, retire_safe)')
    replace('    bus = _bus(', '''    font_busy: uint1_t = boot.busy | active.busy | submit
    scene_command: file_command_t = scene.command
    # Cold boot must publish the font layout before permitting scene ingestion.
    # Once an active font exists, either asset may stage concurrently.
    if (~active.ready) & font_busy:
        scene_command = file_command_t(valid=0, destination=0, operation=0, offset=0, length=0, claim=0, release=0)
    bus = _bus(''')
    replace('        scene.command, board_live_flash.pause)', '        scene_command, board_live_flash.pause)')
    replace('error: uint1_t = boot.font.error | scene.error | fault | render_fault', 'error: uint1_t = boot.font.error | active.error | scene.error | fault | render_fault')
    replace('(boot.font.error & boot.done & reload_seen)', '((boot.font.error & boot.done | active.error) & reload_seen)')
    replace('assets.ready & boot.font.ready & compatible & (~visible)', 'assets.ready & active.ready & compatible & (~visible)')
    replace('busy: uint1_t = boot.busy | scene.busy | bus.busy | awaiting_frame', 'busy: uint1_t = font_busy | scene.busy | bus.busy | awaiting_frame')
    replace('    if scene.done:\n        retire = 1', '    if scene.done | boot.done | active.published:\n        retire = 1')
    start = text.index('    convert = font_conversion', text.index('def read_font():'))
    end = text.index('\n\n\n@MAIN', start)
    text = text[:start] + '''    commit = font_commit
    a: uint10_t = font_request_a
    if commit.write:
        a = commit.write_address
    reading: uint1_t = font_read_enable & render_enable
    result = _font(_font.p0_in_t(addr=a, wr_data=commit.write_data, wr_en=commit.write, valid=commit.write | reading),
                   _font.p1_in_t(addr=font_request_b, valid=reading))
    font_response_a = result.p0.rd_data
    font_response_b = result.p1.rd_data


@MAIN(74.25)
def stage_font():
    convert = font_conversion
    commit = font_commit
    address: uint10_t = convert.write_address
    data: uint36_t = convert.write_data
    writing: uint1_t = font_raw_write | convert.write_enable
    if font_raw_write:
        address = font_raw_address
        data = uint36_t(font_raw_data)
    read_address: uint10_t = convert.read_address
    if commit.read:
        read_address = commit.read_address
    result = _font_stage(_font_stage.p0_in_t(addr=address, wr_data=data, wr_en=writing, valid=writing),
        _font_stage.p1_in_t(addr=read_address, valid=convert.read_enable | commit.read))
    replay_valid: Reg[uint1_t] = 0
    font_repack_response = result.p1.rd_data
    font_stage_response = font_ram_response_t(valid=replay_valid & result.p1.valid,
        address=result.p1.addr, data=result.p1.rd_data)
    replay_valid = commit.read''' + text[end:]
    compile(text, str(source), 'exec')
    source.write_text(text)
